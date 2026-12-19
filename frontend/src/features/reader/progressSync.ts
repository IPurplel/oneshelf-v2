import { ApiError } from '../../api/client';
import type { Locator, Progress, ProgressWrite } from '../../api/types';

export function sameLocator(a: Locator | null, b: Locator | null): boolean {
  if (!a || !b || a.type !== b.type) return false;
  if (a.type === 'pages' && b.type === 'pages') return a.page_index === b.page_index;
  if (a.type === 'epub' && b.type === 'epub')
    return (
      a.spine_index === b.spine_index && Math.round(a.progression * 100) === Math.round(b.progression * 100)
    );
  return false;
}

interface Deps {
  debounceMs: number;
  clientId: string;
  clientLabel: string;
  get(): Promise<Progress>;
  put(body: ProgressWrite): Promise<Progress>;
  beacon(body: ProgressWrite): void;
  onSaved(progress: Progress): void;
  onConflict(server: Progress | null): void;
}

interface Pending {
  locator: Locator;
  fraction: number;
  state?: 'partial' | 'read';
}

/** Cross-device progress with an explicit conflict policy (ARCHITECTURE §8.5, LIB-UX-004). Framework-free. */
export class ProgressSyncCore {
  private baseRevision = 0;
  private local: Locator | null = null;
  private pending: Pending | null = null;
  private last: Pending | null = null;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private conflict: Progress | null = null;

  constructor(private deps: Deps) {}

  async load(): Promise<Progress> {
    const progress = await this.deps.get();
    this.baseRevision = progress.revision;
    this.local = progress.locator;
    this.last = progress.locator ? { locator: progress.locator, fraction: progress.fraction ?? 0 } : null;
    return progress;
  }

  save(locator: Locator, fraction: number, state?: 'partial' | 'read'): void {
    this.local = locator;
    const write: Pending = state ? { locator, fraction, state } : { locator, fraction };
    this.last = write;
    if (this.conflict) {
      this.pending = write;
      return;
    }
    this.pending = write;
    this.clearTimer();
    this.timer = setTimeout(() => {
      this.timer = null;
      void this.send();
    }, this.deps.debounceMs);
  }

  async flush(): Promise<void> {
    this.clearTimer();
    if (this.pending && !this.conflict) await this.send();
  }

  flushBeacon(): void {
    this.clearTimer();
    if (!this.pending || this.conflict) return;
    const write = this.pending;
    this.pending = null;
    this.deps.beacon(this.body(write, this.baseRevision));
  }

  /** Window focus / tab visible: pick up a position written by another device. */
  async refetch(): Promise<void> {
    const server = await this.deps.get();
    if (server.revision <= this.baseRevision) return;
    const ours = server.client_id === this.deps.clientId;
    if (!ours && this.local && server.locator && !sameLocator(this.local, server.locator)) {
      this.clearTimer();
      this.setConflict(server);
      return;
    }
    this.baseRevision = server.revision;
  }

  goThere(): Progress | null {
    const server = this.conflict;
    if (!server) return null;
    this.baseRevision = server.revision;
    this.local = server.locator;
    this.pending = null;
    this.clearTimer();
    this.setConflict(null);
    return server;
  }

  async stayHere(): Promise<void> {
    const server = this.conflict;
    if (!server) return;
    this.baseRevision = server.revision;
    this.setConflict(null);
    const write = this.pending ?? this.last;
    this.pending = null;
    if (write) await this.send(write);
  }

  dispose(): void {
    this.clearTimer();
  }

  private setConflict(server: Progress | null): void {
    this.conflict = server;
    this.deps.onConflict(server);
  }

  private clearTimer(): void {
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
  }

  private body(write: Pending, baseRevision: number): ProgressWrite {
    const body: ProgressWrite = {
      base_revision: baseRevision,
      locator: write.locator,
      fraction: write.fraction,
      client_id: this.deps.clientId,
      client_label: this.deps.clientLabel,
    };
    if (write.state) body.state = write.state;
    return body;
  }

  private async send(explicit?: Pending): Promise<void> {
    const write = explicit ?? this.pending;
    if (!write) return;
    if (!explicit) this.pending = null;
    try {
      const saved = await this.deps.put(this.body(write, this.baseRevision));
      this.baseRevision = saved.revision;
      this.deps.onSaved(saved);
    } catch (error) {
      if (error instanceof ApiError && error.code === 'PROGRESS_CONFLICT' && error.body?.current) {
        this.pending = write;
        this.setConflict(error.body.current);
      }
      // other failures: the next save retries with the latest position
    }
  }
}

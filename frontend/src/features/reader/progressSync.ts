import { ApiError } from '../../api/client';
import type { Locator, Progress, ProgressWrite } from '../../api/types';

export function sameLocator(a: Locator | null, b: Locator | null): boolean {
  if (!a || !b || a.type !== b.type) return false;
  if (a.type === 'pages' && b.type === 'pages')
    // a page of a long strip can be many screens tall: the place on it counts too
    return a.page_index === b.page_index && Math.abs((a.offset ?? 0) - (b.offset ?? 0)) < 0.05;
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
  private sending: Promise<void> | null = null;

  constructor(private deps: Deps) {}

  async load(): Promise<Progress> {
    const progress = await this.deps.get();
    this.baseRevision = progress.revision;
    if (this.local) return progress; // the reader already moved: that place is newer than this answer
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

  /** Also the retry point for a write that failed: visibility, online, unmount. */
  async flush(): Promise<void> {
    this.clearTimer();
    if (this.pending && !this.conflict) await this.send();
  }

  /** This device changed the unit outside save() (mark read): build on that revision, it is not a conflict. */
  adopt(progress: Progress): void {
    this.baseRevision = Math.max(this.baseRevision, progress.revision);
    if (this.conflict) this.setConflict(null);
  }

  flushBeacon(): void {
    this.clearTimer();
    if (!this.pending || this.conflict) return;
    const write = this.pending;
    this.pending = null;
    // a PUT still in flight will have moved the server on by one before the beacon lands
    this.deps.beacon(this.body(write, this.baseRevision + (this.sending ? 1 : 0)));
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
    this.pending = this.pending ?? this.last;
    this.clearTimer();
    await this.send();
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

  /** One PUT in flight at a time; a second caller shares it and the loop picks up the latest position. */
  private send(): Promise<void> {
    if (!this.sending && this.pending) this.sending = this.drain();
    return this.sending ?? Promise.resolve();
  }

  private async drain(): Promise<void> {
    // a running debounce timer means the pending position is not due yet
    do {
      const write = this.pending;
      if (!write) break;
      this.pending = null;
      const body = this.body(write, this.baseRevision);
      try {
        const saved = await this.deps.put(body);
        this.baseRevision = Math.max(this.baseRevision, saved.revision);
        this.deps.onSaved(saved);
      } catch (error) {
        // keep the position unless a newer one is waiting
        this.pending = this.pending ?? write;
        const current =
          error instanceof ApiError && error.code === 'PROGRESS_CONFLICT' ? error.body?.current : undefined;
        if (!current) break; // offline or server trouble: retried by the next save or flush
        const ownWrite = current.client_id === this.deps.clientId && current.revision > body.base_revision;
        const adopted = this.baseRevision > body.base_revision && current.revision <= this.baseRevision;
        if (!ownWrite && !adopted) {
          this.setConflict(current);
          break;
        }
        this.baseRevision = Math.max(this.baseRevision, current.revision);
      }
    } while (!this.timer && !this.conflict);
    this.sending = null;
  }
}

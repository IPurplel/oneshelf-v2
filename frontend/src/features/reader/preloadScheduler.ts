export interface PreloadHandle {
  cancel(): void;
}
/** Starts one image request; `onSettle` is called once on load or error. */
export type PreloadLoader = (url: string, onSettle: () => void) => PreloadHandle;

interface Config {
  ahead: number;
  behind: number;
  maxInflight: number;
  load: PreloadLoader;
}

const withHint = (url: string, hint: 'view' | 'near', retry: number): string =>
  `${url}${url.includes('?') ? '&' : '?'}hint=${hint}${retry ? `&r=${retry}` : ''}`;

/**
 * Pure client preload scheduler (ARCHITECTURE §8.2, plan P5). The page on screen is requested by the visible
 * <img> (hint=view). Only after it settles are neighbours requested (hint=near), at most `maxInflight` at a
 * time; when the index moves, requests outside the new window are cancelled and the new page goes first.
 */
export class PreloadScheduler {
  private pages: string[] = [];
  private current = -1;
  private settled = false;
  private inflight = new Map<number, { url: string; handle: PreloadHandle }>();
  private done = new Map<number, string>();
  private failed = new Set<number>();
  private retries = new Map<number, number>();
  private listeners = new Set<() => void>();

  constructor(private cfg: Config) {}

  setPages(urls: string[]): void {
    this.cancelAll();
    this.pages = urls;
    this.done.clear();
    this.failed.clear();
    this.retries.clear();
    this.current = -1;
    this.settled = false;
  }

  setCurrent(index: number): void {
    this.current = index;
    this.settled = this.done.has(index);
    this.cancelInflight((i) => i === index || i < index - this.cfg.behind || i > index + this.cfg.ahead);
    if (this.settled) this.pump();
    this.emit();
  }

  /** The visible <img> of the current page loaded or failed. */
  currentSettled(index: number): void {
    if (index !== this.current) return;
    this.settled = true;
    if (!this.done.has(index)) this.done.set(index, this.viewUrl(index));
    this.pump();
  }

  /** The URL the visible <img> must use: the one a finished preload already used (browser cache), else hint=view. */
  urlFor(index: number): string {
    return this.done.get(index) ?? this.viewUrl(index);
  }

  isLoaded(index: number): boolean {
    return this.done.has(index);
  }

  /** Re-request a page that failed, from the visible <img>. */
  retry(index: number): void {
    this.retries.set(index, (this.retries.get(index) ?? 0) + 1);
    this.done.delete(index);
    this.failed.delete(index);
    if (index === this.current) this.settled = false;
    this.emit();
  }

  subscribe(fn: () => void): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  dispose(): void {
    this.cancelAll();
    this.listeners.clear();
  }

  private viewUrl(index: number): string {
    return withHint(this.pages[index] ?? '', 'view', this.retries.get(index) ?? 0);
  }

  private emit(): void {
    for (const fn of this.listeners) fn();
  }

  private cancelInflight(predicate: (index: number) => boolean): void {
    for (const [index, entry] of [...this.inflight]) {
      if (!predicate(index)) continue;
      entry.handle.cancel();
      this.inflight.delete(index);
    }
  }

  private cancelAll(): void {
    this.cancelInflight(() => true);
  }

  private candidates(): number[] {
    const out: number[] = [];
    for (let k = 1; k <= this.cfg.ahead; k++) out.push(this.current + k);
    for (let k = 1; k <= this.cfg.behind; k++) out.push(this.current - k);
    return out.filter((i) => i >= 0 && i < this.pages.length);
  }

  private pump(): void {
    if (!this.settled || this.current < 0) return;
    for (const index of this.candidates()) {
      if (this.inflight.size >= this.cfg.maxInflight) return;
      if (this.done.has(index) || this.inflight.has(index) || this.failed.has(index)) continue;
      const url = withHint(this.pages[index] ?? '', 'near', this.retries.get(index) ?? 0);
      const entry = { url, handle: { cancel() {} } as PreloadHandle };
      this.inflight.set(index, entry);
      entry.handle = this.cfg.load(url, () => {
        if (this.inflight.get(index) !== entry) return;
        this.inflight.delete(index);
        this.done.set(index, url);
        this.pump();
        this.emit();
      });
    }
  }
}

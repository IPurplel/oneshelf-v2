/** Stands in for `Image` (jsdom loads none). A cover loads at the width at the end of its id (`c-name-175`), 600 without. */
export class FakeImage {
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  naturalWidth = 0;
  set src(url: string) {
    this.naturalWidth = Number(/-(\d{3,})$/.exec(url)?.[1] ?? 600);
    setTimeout(() => this.onload?.(), 0);
  }
}

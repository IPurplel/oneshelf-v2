export function progressionOf(scrollTop: number, scrollHeight: number, clientHeight: number): number {
  const range = scrollHeight - clientHeight;
  if (range <= 0) return 0;
  return Math.min(1, Math.max(0, scrollTop / range));
}

export function fractionOf(spineIndex: number, progression: number, spineCount: number): number {
  if (spineCount <= 0) return 0;
  return Math.min(1, Math.max(0, (spineIndex + progression) / spineCount));
}

export function scrollTopFor(progression: number, scrollHeight: number, clientHeight: number): number {
  return Math.max(0, (scrollHeight - clientHeight) * progression);
}

export function clampIndex(index: number, count: number): number {
  return Math.min(Math.max(0, index), Math.max(0, count - 1));
}

/** The server rewrites internal EPUB links to `#os:{spine_index}:{fragment}` (phase-1 plan P5). */
export function parseInternalHref(href: string): { spineIndex: number; fragment: string | null } | null {
  const match = /^#os:(\d+)(?::(.*))?$/.exec(href);
  if (!match) return null;
  return { spineIndex: Number(match[1]), fragment: match[2] ? match[2] : null };
}

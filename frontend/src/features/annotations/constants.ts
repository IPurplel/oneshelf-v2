/** Mirrors of the server caps (settings/defaults.py phase-5 block) that the client needs before it sends. */
export const ANCHOR_CONTEXT_CHARS = 32;
export const HIGHLIGHT_QUOTE_MAX_CHARS = 2000;
export const HIGHLIGHT_NOTE_MAX_CHARS = 2000;
export const BOOKMARK_LABEL_MAX_CHARS = 120;
/** an EPUB bookmark counts as "here" while the reader is within this fraction of the section */
export const EPUB_BOOKMARK_TOLERANCE = 0.03;
/** smallest drawn rectangle (fraction of the page side) that counts as a highlight, not a stray click */
export const MIN_REGION_FRACTION = 0.02;

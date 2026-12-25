const SIZE = 8;
const LIGHT = 235; // every channel above this: near-white paper or a blank margin
const DARK = 20; // every channel below this: near-black frame or letterbox

/** Mean colour of the usable pixels as "r g b" (the channels `--cover-tint` takes), or null if none qualify. */
export function averagePixels(image: Pick<ImageData, 'data'>): string | null {
  const { data } = image;
  let r = 0;
  let g = 0;
  let b = 0;
  let n = 0;
  for (let i = 0; i + 3 < data.length; i += 4) {
    const pr = data[i] as number;
    const pg = data[i + 1] as number;
    const pb = data[i + 2] as number;
    if ((data[i + 3] as number) < 128) continue;
    if (pr > LIGHT && pg > LIGHT && pb > LIGHT) continue;
    if (pr < DARK && pg < DARK && pb < DARK) continue;
    r += pr;
    g += pg;
    b += pb;
    n += 1;
  }
  return n === 0 ? null : `${Math.round(r / n)} ${Math.round(g / n)} ${Math.round(b / n)}`;
}

const HUES = 12;
const VIVID = 48;

/**
 * The colour a cover is remembered by, as "r g b": the mean of its strongest hue, where a pixel counts by how colourful it
 * is. A plain mean turns an orange and blue cover into grey. A cover without colour (black and white manga) gives its mean.
 */
export function dominantPixels(image: Pick<ImageData, 'data'>): string | null {
  const { data } = image;
  const bins = Array.from({ length: HUES }, () => ({ r: 0, g: 0, b: 0, weight: 0 }));
  let pixels = 0;
  for (let i = 0; i + 3 < data.length; i += 4) {
    const r = data[i] as number;
    const g = data[i + 1] as number;
    const b = data[i + 2] as number;
    const max = Math.max(r, g, b);
    const chroma = max - Math.min(r, g, b);
    if ((data[i + 3] as number) < 128) continue;
    pixels += 1;
    if (chroma < 24) continue;
    const hue =
      max === r ? ((g - b) / chroma + 6) % 6 : max === g ? (b - r) / chroma + 2 : (r - g) / chroma + 4;
    const weight = Math.min(chroma, VIVID); // past this, area decides: a small gold sun does not outvote a blue sea
    const bin = bins[Math.floor((hue / 6) * HUES) % HUES] as (typeof bins)[number];
    bin.r += r * weight;
    bin.g += g * weight;
    bin.b += b * weight;
    bin.weight += weight;
  }
  const top = bins.reduce((a, b) => (b.weight > a.weight ? b : a));
  if (pixels === 0 || top.weight < pixels * 4) return averagePixels(image);
  const of = (sum: number) => Math.round(sum / top.weight);
  return `${of(top.r)} ${of(top.g)} ${of(top.b)}`;
}

/**
 * Is this a wide picture on a 2:3 card? The server centres strips and banners on one plain colour (core/coverpad.py), so
 * the top and the bottom fifth of the card are that colour and nothing else.
 */
export function isPadded(image: Pick<ImageData, 'data' | 'width' | 'height'>): boolean {
  const { data, width, height } = image;
  const band = Math.floor(height / 5);
  if (band === 0) return false;
  for (let y = 0; y < height; y += 1) {
    if (y >= band && y < height - band) continue;
    for (let x = 0; x < width; x += 1) {
      const i = (y * width + x) * 4;
      for (let c = 0; c < 3; c += 1) {
        if (Math.abs((data[i + c] as number) - (data[c] as number)) > 8) return false;
      }
    }
  }
  return true;
}

/** Draws the loaded cover into a small canvas and reads it. null on any failure (tainted canvas, no canvas). */
function readCover<T>(img: HTMLImageElement, size: number, read: (image: ImageData) => T): T | null {
  try {
    const canvas = document.createElement('canvas');
    canvas.width = size;
    canvas.height = size;
    const ctx = canvas.getContext('2d', { willReadFrequently: true });
    if (!ctx) return null;
    ctx.drawImage(img, 0, 0, size, size);
    return read(ctx.getImageData(0, 0, size, size));
  } catch {
    return null;
  }
}

export const averageCoverColour = (img: HTMLImageElement) => readCover(img, SIZE, averagePixels);
export const dominantCoverColour = (img: HTMLImageElement) => readCover(img, 24, dominantPixels);
export const isPaddedCover = (img: HTMLImageElement) => readCover(img, 20, isPadded) ?? false;

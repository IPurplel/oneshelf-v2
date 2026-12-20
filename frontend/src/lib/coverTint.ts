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

/** Draws the loaded cover into an 8x8 canvas and averages it. null on any failure (tainted canvas, no canvas). */
export function averageCoverColour(img: HTMLImageElement): string | null {
  try {
    const canvas = document.createElement('canvas');
    canvas.width = SIZE;
    canvas.height = SIZE;
    const ctx = canvas.getContext('2d', { willReadFrequently: true });
    if (!ctx) return null;
    ctx.drawImage(img, 0, 0, SIZE, SIZE);
    return averagePixels(ctx.getImageData(0, 0, SIZE, SIZE));
  } catch {
    return null;
  }
}

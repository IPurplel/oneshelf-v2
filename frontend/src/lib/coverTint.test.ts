import { averageCoverColour, averagePixels, dominantPixels, isPadded } from './coverTint';

const px = (...rgba: number[]) => ({ data: new Uint8ClampedArray(rgba) }) as unknown as ImageData;

describe('averagePixels', () => {
  it('averages opaque mid-tone pixels to "r g b"', () => {
    expect(averagePixels(px(100, 50, 0, 255, 200, 150, 100, 255))).toBe('150 100 50');
  });

  it('skips near-white, near-black and transparent pixels', () => {
    expect(averagePixels(px(255, 255, 255, 255, 0, 0, 0, 255, 90, 60, 30, 255, 10, 10, 10, 0))).toBe(
      '90 60 30',
    );
  });

  it('returns null when nothing usable is left', () => {
    expect(averagePixels(px(250, 250, 250, 255, 5, 5, 5, 255))).toBeNull();
  });
});

describe('dominantPixels', () => {
  it('takes the strongest hue instead of mixing two into grey', () => {
    expect(dominantPixels(px(220, 120, 20, 255, 220, 120, 20, 255, 20, 90, 200, 255))).toBe('220 120 20');
  });

  it('a small bright spot does not outvote the ground it is on', () => {
    const ground = [46, 90, 60, 255];
    expect(dominantPixels(px(...ground, ...ground, ...ground, 255, 190, 0, 255))).toBe('46 90 60');
  });

  it('gives the mean of a cover without colour', () => {
    expect(dominantPixels(px(100, 100, 100, 255, 140, 140, 140, 255))).toBe('120 120 120');
  });

  it('is null for a cover that is only paper and ink', () => {
    expect(dominantPixels(px(250, 250, 250, 255, 5, 5, 5, 255))).toBeNull();
  });
});

describe('isPadded', () => {
  /** 10 rows of 2 pixels: `ground` everywhere but the rows from..to */
  const card = (ground: number, from: number, to: number) =>
    ({
      width: 2,
      height: 10,
      data: new Uint8ClampedArray(
        Array.from({ length: 10 }, (_, y) =>
          Array.from({ length: 2 }, (_, x) =>
            y >= from && y < to ? [40 * x, 20 * y, 90, 255] : [ground, ground, ground, 255],
          ),
        ).flat(2),
      ),
    }) as unknown as ImageData;

  it('knows a strip centred on a plain card, whatever its colour', () => {
    expect(isPadded(card(255, 3, 7))).toBe(true);
    expect(isPadded(card(30, 2, 8))).toBe(true);
  });

  it('a cover drawn to one of its edges is not one', () => {
    expect(isPadded(card(255, 0, 7))).toBe(false);
    expect(isPadded(card(255, 3, 10))).toBe(false);
  });
});

describe('averageCoverColour', () => {
  it('returns null where a canvas is unavailable (jsdom)', () => {
    expect(averageCoverColour(document.createElement('img'))).toBeNull();
  });

  it('returns null when reading the pixels throws (tainted canvas)', () => {
    const real = document.createElement.bind(document);
    vi.spyOn(document, 'createElement').mockImplementation((tag: string) => {
      const el = real(tag);
      if (tag === 'canvas') {
        (el as HTMLCanvasElement).getContext = (() => ({
          drawImage() {},
          getImageData() {
            throw new DOMException('tainted', 'SecurityError');
          },
        })) as never;
      }
      return el;
    });
    expect(averageCoverColour(document.createElement('img'))).toBeNull();
    vi.restoreAllMocks();
  });
});

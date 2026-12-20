import { averageCoverColour, averagePixels } from './coverTint';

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

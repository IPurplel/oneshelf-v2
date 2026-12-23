import { sourceOrder } from './hooks';

const ARABIC_FIRST = [
  '3asq',
  'mangadex',
  'noorbook',
  'safahat',
  'aco',
  'openiti',
  'wikisource',
  'arwikibooks',
  'islamhouse',
  'archive',
  'peppercarrot',
  'dadd',
  'storybooks',
  'gutenberg',
  'standardebooks',
  'fadedpage',
  'enwikisource',
  'enwikibooks',
  'oapen',
  'openstax',
  'letsread',
  'xkcd',
  'grisebouille',
  'webtoon',
  'tapas',
  'arxiv',
  'aozora',
  'ebookslibres',
  'wolnelektury',
  'ganjoor',
];

const OTHER_FIRST = [
  'mangadex',
  'gutenberg',
  'standardebooks',
  'fadedpage',
  'enwikisource',
  'enwikibooks',
  'archive',
  'oapen',
  'openstax',
  'letsread',
  'arxiv',
  'xkcd',
  'webtoon',
  'tapas',
  'grisebouille',
  'aozora',
  'ebookslibres',
  'wolnelektury',
  'ganjoor',
  '3asq',
  'noorbook',
  'safahat',
  'aco',
  'openiti',
  'wikisource',
  'arwikibooks',
  'islamhouse',
  'peppercarrot',
  'dadd',
  'storybooks',
];

describe('sourceOrder', () => {
  it.each(['ar', 'AR', 'ar-SA'])('puts the Arabic sources first for %s', (language) => {
    expect(sourceOrder(language)).toEqual(ARABIC_FIRST);
  });

  it.each(['en', 'ja', undefined])('keeps the international order for %s', (language) => {
    expect(sourceOrder(language)).toEqual(OTHER_FIRST);
  });

  it('lists the same sources in both orders', () => {
    expect([...sourceOrder('ar')].sort()).toEqual([...sourceOrder('en')].sort());
  });
});

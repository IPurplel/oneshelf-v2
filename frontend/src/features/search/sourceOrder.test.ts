import { sourceOrder } from './hooks';

const ARABIC_FIRST = [
  '3asq',
  'mangadex',
  'noorbook',
  'safahat',
  'aco',
  'openiti',
  'wikisource',
  'archive',
  'peppercarrot',
  'dadd',
  'gutenberg',
  'standardebooks',
  'fadedpage',
  'oapen',
  'openstax',
  'xkcd',
  'webtoon',
  'tapas',
  'arxiv',
];

const OTHER_FIRST = [
  'mangadex',
  'gutenberg',
  'standardebooks',
  'fadedpage',
  'archive',
  'oapen',
  'openstax',
  'arxiv',
  'xkcd',
  'webtoon',
  'tapas',
  '3asq',
  'noorbook',
  'safahat',
  'aco',
  'openiti',
  'wikisource',
  'peppercarrot',
  'dadd',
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

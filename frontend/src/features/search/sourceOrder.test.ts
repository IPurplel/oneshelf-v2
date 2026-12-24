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
  'arwikiquote',
  'archive',
  'peppercarrot',
  'dadd',
  'storybooks',
  'gutenberg',
  'standardebooks',
  'fadedpage',
  'enwikisource',
  'enwikibooks',
  'enwikiquote',
  'oapen',
  'openstax',
  'siyavula',
  'factbook',
  'nasa',
  'letsread',
  'xkcd',
  'grisebouille',
  'mimieunice',
  'sandraandwoo',
  'blackjack',
  'webtoon',
  'tapas',
  'arxiv',
  'aozora',
  'ebookslibres',
  'wolnelektury',
  'ganjoor',
  'eswikisource',
  'dewikisource',
  'itwikisource',
  'fawikisource',
  'trwikisource',
  'urwikisource',
  'greentea',
];

const OTHER_FIRST = [
  'mangadex',
  'gutenberg',
  'standardebooks',
  'fadedpage',
  'enwikisource',
  'enwikibooks',
  'enwikiquote',
  'archive',
  'oapen',
  'openstax',
  'siyavula',
  'factbook',
  'nasa',
  'letsread',
  'arxiv',
  'xkcd',
  'webtoon',
  'tapas',
  'grisebouille',
  'mimieunice',
  'sandraandwoo',
  'blackjack',
  'aozora',
  'ebookslibres',
  'wolnelektury',
  'ganjoor',
  'eswikisource',
  'dewikisource',
  'itwikisource',
  'fawikisource',
  'trwikisource',
  'urwikisource',
  'greentea',
  '3asq',
  'noorbook',
  'safahat',
  'aco',
  'openiti',
  'wikisource',
  'arwikibooks',
  'arwikiquote',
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

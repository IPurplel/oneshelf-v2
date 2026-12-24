import { sourceOrder } from './hooks';

const ARABIC_FIRST = [
  '3asq',
  'mangadex',
  'noorbook',
  'safahat',
  'aco',
  'openiti',
  'wikisource',
  'arwikiquote',
  'archive',
  'peppercarrot',
  'positivenegatives',
  'gutenberg',
  'standardebooks',
  'fadedpage',
  'enwikisource',
  'enwikiquote',
  'nasa',
  'freenovels',
  'womenwriters',
  'scp',
  'pgau',
  'tomorrows',
  'xkcd',
  'grisebouille',
  'mimieunice',
  'sandraandwoo',
  'dieselsweeties',
  'blackjack',
  'revoy',
  'untcomics',
  'webtoon',
  'tapas',
  'scidev',
];

const OTHER_FIRST = [
  'mangadex',
  'gutenberg',
  'standardebooks',
  'fadedpage',
  'enwikisource',
  'enwikiquote',
  'archive',
  'nasa',
  'freenovels',
  'womenwriters',
  'scp',
  'pgau',
  'tomorrows',
  'xkcd',
  'webtoon',
  'tapas',
  'grisebouille',
  'mimieunice',
  'sandraandwoo',
  'dieselsweeties',
  'blackjack',
  'revoy',
  'untcomics',
  'positivenegatives',
  '3asq',
  'noorbook',
  'safahat',
  'aco',
  'openiti',
  'wikisource',
  'arwikiquote',
  'peppercarrot',
  'scidev',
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

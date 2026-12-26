import { listing } from '../shelf/testdata';
import { matchScore, normalise } from './match';

describe('normalise', () => {
  it.each([
    ['أَلْفُ لَيْلَةٍ وَلَيْلَة', 'الف ليله وليله'],
    ['إسلام آمال', 'اسلام امال'],
    ['مستشفى  ـــ الحياة', 'مستشفي الحياه'],
    ['  One-Piece: Party!  ', 'one piece party'],
    ['Pokémon ٢', 'pokemon 2'],
  ])('%s', (raw, out) => expect(normalise(raw)).toBe(out));
});

describe('matchScore', () => {
  const book = (title: string, alt: string[] = []) => listing({ title, alt_titles: alt });
  it('ranks exact over start over all words over nothing', () => {
    expect(matchScore(book('ون بيس'), 'ون بيس')).toBe(3);
    expect(matchScore(book('One Piece Party'), 'one piece')).toBe(2);
    expect(matchScore(book('The Story of One Piece'), 'piece one')).toBe(1);
    expect(matchScore(book('Vagabond'), 'one piece')).toBe(0);
  });
  it('reads alternative titles, and forgives the Arabic article', () => {
    expect(matchScore(book('ون بيس', ['One Piece']), 'one piece')).toBe(3);
    expect(matchScore(book('البخلاء'), 'بخلاء')).toBe(3);
    expect(matchScore(book('المقدّمة'), 'المقدمه')).toBe(3);
  });
  it('a single letter matches only a title that is that letter', () => {
    expect(matchScore(book('ا ب ت'), 'ا')).toBe(0);
    expect(matchScore(book('X'), 'x')).toBe(3);
  });
});

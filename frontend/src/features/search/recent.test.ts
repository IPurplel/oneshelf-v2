import { addRecent, readRecent, writeRecent } from './recent';

afterEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
});

it('keeps the newest first, once each, at most eight', () => {
  let list: string[] = [];
  for (const q of ['1', '2', '3', '4', '5', '6', '7', '8', '9', '2']) list = addRecent(list, q);
  expect(list).toEqual(['2', '9', '8', '7', '6', '5', '4', '3']);
});

it('is per profile and survives a broken or missing storage', () => {
  writeRecent('a', ['x']);
  expect(readRecent('a')).toEqual(['x']);
  expect(readRecent('b')).toEqual([]);
  localStorage.setItem('oneshelf.search.recent.a', '{not json');
  expect(readRecent('a')).toEqual([]);
  localStorage.setItem('oneshelf.search.recent.a', '{"a":1}');
  expect(readRecent('a')).toEqual([]);
  vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
    throw new Error('denied');
  });
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
    throw new Error('full');
  });
  expect(readRecent('a')).toEqual([]);
  expect(() => writeRecent('a', ['y'])).not.toThrow();
});

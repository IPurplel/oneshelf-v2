import { render } from '@testing-library/react';
import { joinedWords } from './joinedWords';

const html = (title: string) => render(<p>{joinedWords(title)}</p>).container.innerHTML;

describe('joinedWords', () => {
  it('lets a long name written as one word break between its words', () => {
    expect(html('MiniFantasyTheater')).toBe('<p>Mini<wbr>Fantasy<wbr>Theater</p>');
  });

  it('leaves short words, spaced titles and Arabic as they are', () => {
    for (const title of ['MangaDex', 'McDonald', 'The Ravages of Time', 'ألف ليلة وليلة'])
      expect(html(title)).toBe(`<p>${title}</p>`);
  });

  it('touches only the long word of a title', () => {
    expect(html('OneShelf MiniFantasyTheater')).toBe('<p>OneShelf Mini<wbr>Fantasy<wbr>Theater</p>');
  });
});

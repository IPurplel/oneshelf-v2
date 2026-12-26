import { Fragment, type ReactNode } from 'react';

/** A word this long may not fit on a line of a large title. */
const LONG = 13;

/** A name written as one word ("MiniFantasyTheater") may break before its inner capitals, not in the middle of a word. */
export function joinedWords(title: string): ReactNode {
  const parts = title
    .split(/(\s+)/)
    .flatMap((word) =>
      word.length < LONG ? [word] : word.split(/(?<=\p{Ll})(?=\p{Lu})/u).flatMap(withBreaks),
    );
  return parts.map((part, i) => (
    // biome-ignore lint/suspicious/noArrayIndexKey: the parts of one fixed text never move
    <Fragment key={i}>{part === null ? <wbr /> : part}</Fragment>
  ));
}

const withBreaks = (part: string, i: number): (string | null)[] => (i === 0 ? [part] : [null, part]);

import { type ReactNode, useId } from 'react';
import { Link, useNavigate } from 'react-router';
import type { ContinueItem } from '../../api/types';
import { Button } from '../../components/Button';
import { Cover } from '../../components/Cover';
import { Stage, useCoverColour } from '../../components/Stage';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { NewBadge } from '../follows/NewBadge';
import { StandingBook, standingTitle } from '../stage/StandingBook';
import { chapterLabel, continueTarget, nextLabel, useOpeningCover } from './continueItem';

/** The first Continue item on a phone or tablet: the page's stage, lit by the cover of the book being read, with its
 * reading line along the stage's foot (DESIGN §7). */
export function ContinueStage({
  item,
  top,
  newUnits,
}: {
  item: ContinueItem;
  top: ReactNode;
  newUnits: number;
}) {
  const { t, tn, formatPercent } = useT();
  const navigate = useNavigate();
  const titleId = useId();
  const { tint, onImage } = useCoverColour(item.work.cover_id);
  const opening = useOpeningCover();
  const to = continueTarget(item);
  const read = item.state === 'read';
  // the button names a numbered chapter; the line above it says only what the button does not
  const chapter = read ? nextLabel(item, t) : item.unit.number ? '' : chapterLabel(item, t);
  const fraction = read ? null : item.fraction;
  const percent = t('home.continue.percent', { percent: formatPercent(item.fraction ?? 0) });
  const cta = read
    ? t('home.cta.next')
    : item.unit.number
      ? t('home.cta.chapter', { chapter: item.unit.number })
      : t('home.cta.generic');

  return (
    <Stage
      tint={item.work.cover_id ? tint : null}
      labelledBy={titleId}
      className="pt-4"
      place={{ value: fraction, label: percent }}
    >
      <div data-lead>
        {top}
        <StandingBook
          cover={
            <Link
              to={to}
              viewTransition
              tabIndex={-1}
              aria-hidden="true"
              onClick={opening.onClick}
              className="block no-underline"
            >
              <Cover
                key={item.work.cover_id}
                coverId={item.work.cover_id}
                title={item.work.title}
                size="lg"
                className="border-0"
                onImage={onImage}
                {...opening.cover}
              />
            </Link>
          }
          action={
            <Button
              variant="primary"
              className="w-full sm:w-auto sm:px-6"
              onClick={(event) => {
                opening.onClick(event);
                navigate(to, { viewTransition: true });
              }}
            >
              <bdi>{cta}</bdi>
            </Button>
          }
        >
          <div data-lead-text className="w-full min-w-0">
            <Link
              to={to}
              viewTransition
              onClick={opening.onClick}
              className="flex w-full min-w-0 flex-col items-start gap-2 text-text no-underline"
            >
              <h2
                id={titleId}
                dir="auto"
                className={cx('os-title line-clamp-3 w-full font-semibold', standingTitle(item.work.title))}
              >
                {item.work.title}
              </h2>
              <span className="flex w-full min-w-0 flex-wrap gap-x-4 text-body text-text-muted">
                {chapter ? (
                  <bdi dir="auto" className="min-w-0 truncate">
                    {chapter}
                  </bdi>
                ) : null}
                {fraction !== null ? <bdi className="tabular-nums">{percent}</bdi> : null}
              </span>
              {newUnits ? (
                <span className="flex">
                  <NewBadge count={newUnits} />
                  <span className="sr-only">{tn('follows.badge.new', newUnits)}</span>
                </span>
              ) : null}
            </Link>
          </div>
        </StandingBook>
      </div>
    </Stage>
  );
}

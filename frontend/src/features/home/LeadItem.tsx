import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { coverUrl } from '../../api/client';
import type { ContinueItem } from '../../api/types';
import { Button } from '../../components/Button';
import { Cover } from '../../components/Cover';
import { ProgressLine } from '../../components/ProgressLine';
import { useT } from '../../i18n';
import { averageCoverColour } from '../../lib/coverTint';
import { cx } from '../../lib/cx';

/** The cover's mean colour for the band behind it, or null while loading or when it cannot be read. */
function useCoverTint(coverId: string | null): string | null {
  const [tint, setTint] = useState<string | null>(null);
  useEffect(() => {
    setTint(null);
    if (!coverId || typeof Image === 'undefined') return;
    const img = new Image();
    let live = true;
    img.onload = () => {
      if (live) setTint(averageCoverColour(img));
    };
    img.src = coverUrl(coverId);
    return () => {
      live = false;
      img.onload = null;
    };
  }, [coverId]);
  return tint;
}

/** «التالي: الفصل 6»: which chapter comes next, by number when it has one. */
export const nextLabel = (item: ContinueItem, t: ReturnType<typeof useT>['t']): string =>
  item.next_unit?.number
    ? t('home.continue.nextChapter', { chapter: item.next_unit.number })
    : t('home.continue.next');

/** The first Continue item as a resume card: wide row on desktop, stacked on phones, with the screen's one primary
 * button. A functional resume card, not a hero (DESIGN §7 Home, S-9). */
export function LeadItem({
  item,
  to,
  armed,
  onArm,
}: {
  item: ContinueItem;
  to: string;
  armed: boolean;
  onArm: () => void;
}) {
  const { t, formatPercent } = useT();
  const navigate = useNavigate();
  const tint = useCoverTint(item.work.cover_id);
  const numbered = item.unit.number ? t('home.continue.chapter', { chapter: item.unit.number }) : null;
  // a book's unit title is often the work title again: say it once
  const chapter =
    numbered ?? (item.unit.title && item.unit.title !== item.work.title ? item.unit.title : null);
  const cta =
    item.state === 'read'
      ? t('home.cta.next')
      : item.unit.number
        ? t('home.cta.chapter', { chapter: item.unit.number })
        : t('home.cta.generic');
  const fraction = item.state === 'read' ? null : item.fraction;
  const percent = t('home.continue.percent', { percent: formatPercent(item.fraction ?? 0) });

  return (
    <div
      data-lead
      className={cx(
        'rounded-control p-4 sm:col-span-full md:p-5 lg:col-span-4 xl:col-span-3',
        tint ? 'os-tint' : 'bg-surface-sunk',
      )}
      {...(tint ? { style: { '--cover-tint': tint } as React.CSSProperties } : {})}
    >
      {/* the lead puts the manga obi band here (F-G's components/Obi.tsx), anchored to the cover's inline-end edge */}
      <div className="flex items-start gap-4 md:items-center md:gap-6">
        <Link
          to={to}
          viewTransition
          tabIndex={-1}
          aria-hidden="true"
          onPointerDown={onArm}
          onClick={onArm}
          className="block w-24 shrink-0 md:w-40 xl:w-44"
        >
          <Cover
            coverId={item.work.cover_id}
            title={item.work.title}
            size="lg"
            lift
            {...(armed ? { transitionName: 'os-cover' } : {})}
          />
        </Link>
        <div data-lead-text className="flex min-w-0 max-w-[44ch] flex-1 flex-col gap-2">
          <Link
            to={to}
            viewTransition
            onPointerDown={onArm}
            onClick={onArm}
            className="flex min-w-0 flex-col gap-2 text-text no-underline"
          >
            <span className="font-read text-title-3 font-semibold">
              <bdi>{item.work.title}</bdi>
            </span>
            {item.state === 'read' ? (
              <span className="text-small text-text-muted">{nextLabel(item, t)}</span>
            ) : chapter ? (
              <span className="text-small text-text-muted">
                <bdi>{chapter}</bdi>
              </span>
            ) : null}
            {fraction !== null ? (
              <span className="flex flex-col gap-1">
                <ProgressLine value={fraction} label={percent} animate />
                <span className="text-caption text-text-muted">
                  <bdi>{percent}</bdi>
                </span>
              </span>
            ) : null}
          </Link>
          <Button
            variant="primary"
            className="mt-2 self-start"
            onPointerDown={onArm}
            onClick={() => {
              onArm();
              navigate(to, { viewTransition: true });
            }}
          >
            <bdi>{cta}</bdi>
          </Button>
        </div>
      </div>
    </div>
  );
}

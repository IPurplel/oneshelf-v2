import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { coverUrl } from '../../api/client';
import type { ContinueItem } from '../../api/types';
import { Button } from '../../components/Button';
import { Cover } from '../../components/Cover';
import { ProgressLine } from '../../components/ProgressLine';
import { useT } from '../../i18n';
import { averageCoverColour } from '../../lib/coverTint';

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
  const chapter = item.unit.number
    ? t('home.continue.chapter', { chapter: item.unit.number })
    : (item.unit.title ?? '');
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
      className="os-tint flex flex-col gap-4 rounded-control p-4 md:flex-row md:items-center md:gap-6 md:p-5"
      {...(tint ? { style: { '--cover-tint': tint } as React.CSSProperties } : {})}
    >
      <Link
        to={to}
        viewTransition
        onPointerDown={onArm}
        onClick={onArm}
        className="flex w-full min-w-0 flex-col gap-4 text-text no-underline md:flex-row md:items-center md:gap-6"
      >
        <span aria-hidden="true" className="block w-40 shrink-0 max-md:mx-auto">
          <Cover
            coverId={item.work.cover_id}
            title={item.work.title}
            size="lg"
            lift
            {...(armed ? { transitionName: 'os-cover' } : {})}
          />
        </span>
        <span className="flex min-w-0 flex-1 flex-col gap-2">
          <span className="font-read text-title-3 font-semibold">
            <bdi>{item.work.title}</bdi>
          </span>
          {item.state === 'read' ? (
            <span className="text-small text-text-muted">{t('home.continue.next')}</span>
          ) : (
            <span className="text-small text-text-muted">
              <bdi>{chapter}</bdi>
            </span>
          )}
          {fraction !== null ? (
            <span className="flex flex-col gap-1">
              <ProgressLine value={fraction} label={percent} className="os-fill" />
              <span className="text-caption text-text-muted">
                <bdi>{percent}</bdi>
              </span>
            </span>
          ) : null}
        </span>
      </Link>
      <Button
        variant="primary"
        className="md:shrink-0"
        onPointerDown={onArm}
        onClick={() => {
          onArm();
          navigate(to, { viewTransition: true });
        }}
      >
        <bdi>{cta}</bdi>
      </Button>
    </div>
  );
}

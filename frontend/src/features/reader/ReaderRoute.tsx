import { useQuery } from '@tanstack/react-query';
import { ExternalLink } from 'lucide-react';
import { useEffect } from 'react';
import { useParams, useSearchParams } from 'react-router';
import type { ReaderContext } from '../../api/types';
import { useT } from '../../i18n';
import { sourceRemoved } from '../../lib/sourceName';
import { parseAt } from '../annotations/anchors';
import { useSources } from '../search/hooks';
import { ChromeAnchor } from './ChromeControls';
import { EpubReader } from './EpubReader';
import { PagesReader } from './PagesReader';
import { markOpen } from './perf';
import { InlineError, ReaderFrame, ReaderLoading } from './ReaderFrame';
import { readerContextQuery } from './readerApi';

/** `/read/:unitId`: loads the reader context (E29) and picks the reader for its `kind`. */
export default function ReaderRoute() {
  const { unitId = '' } = useParams();
  return <ReaderForUnit key={unitId} unitId={unitId} />;
}

function ReaderForUnit({ unitId }: { unitId: string }) {
  useEffect(() => markOpen(), []);
  const { t } = useT();
  const ctx = useQuery({ ...readerContextQuery(unitId), refetchOnWindowFocus: false });
  if (ctx.isError)
    return (
      <ReaderFrame backTo="/" backLabel={t('reader.back.home')}>
        <InlineError error={ctx.error} onRetry={() => void ctx.refetch()} />
      </ReaderFrame>
    );
  if (ctx.isPending) return <ReaderLoading />;
  return <ReaderByKind ctx={ctx.data} />;
}

/** Why a unit can't be opened; its own component so that only this case asks for the source list. */
function Unavailable({ sourceId }: { sourceId: string }) {
  const { t } = useT();
  const sources = useSources();
  if (sources.isPending) return null;
  return t(sourceRemoved(sourceId, sources.data?.items) ? 'reader.sourceRemoved' : 'reader.unavailable');
}

const safeUrl = (url: string | null): string | null => (url && /^https?:\/\//i.test(url) ? url : null);

function ReaderByKind({ ctx }: { ctx: ReaderContext }) {
  const { t } = useT();
  // `?at=` (an encoded locator) opens at a bookmark.
  const [search] = useSearchParams();
  const at = parseAt(search.get('at'));
  const backTo = `/works/${ctx.work.id}`;
  if (ctx.kind === 'pages') return <PagesReader ctx={ctx} at={at} />;
  if (ctx.kind === 'epub') return <EpubReader ctx={ctx} at={at} />;
  const external = ctx.kind === 'external' ? safeUrl(ctx.unit.external_url) : null;
  return (
    <ReaderFrame backTo={backTo}>
      <div className="flex flex-col items-start gap-5">
        {/* one sentence in the title face and the one way on, as an empty page has them (DESIGN §9) */}
        <p className="text-balance font-title text-title-2 font-semibold">
          {ctx.kind === 'external' ? t('reader.external') : <Unavailable sourceId={ctx.track.source_id} />}
        </p>
        {external ? (
          <ChromeAnchor variant="primary" href={external}>
            {t('reader.external.open')}
            <ExternalLink aria-hidden="true" size={20} strokeWidth={1.75} />
          </ChromeAnchor>
        ) : null}
      </div>
    </ReaderFrame>
  );
}

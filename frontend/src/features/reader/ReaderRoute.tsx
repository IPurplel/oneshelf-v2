import { useQuery } from '@tanstack/react-query';
import { useEffect } from 'react';
import { useParams } from 'react-router';
import { keys } from '../../api/keys';
import type { ReaderContext } from '../../api/types';
import { useT } from '../../i18n';
import { ChromeAnchor } from './ChromeControls';
import { EpubReader } from './EpubReader';
import { PagesReader } from './PagesReader';
import { markOpen } from './perf';
import { InlineError, ReaderFrame, ReaderLoading } from './ReaderFrame';
import { fetchContext } from './readerApi';

/** `/read/:unitId`: loads the reader context (E29) and picks the reader for its `kind`. */
export default function ReaderRoute() {
  const { unitId = '' } = useParams();
  return <ReaderForUnit key={unitId} unitId={unitId} />;
}

function ReaderForUnit({ unitId }: { unitId: string }) {
  useEffect(() => markOpen(), []);
  const ctx = useQuery({
    queryKey: keys.reader(unitId),
    queryFn: () => fetchContext(unitId),
    staleTime: 60_000,
    refetchOnWindowFocus: false,
  });
  if (ctx.isError)
    return (
      <ReaderFrame backTo="/">
        <InlineError error={ctx.error} onRetry={() => void ctx.refetch()} />
      </ReaderFrame>
    );
  if (ctx.isPending) return <ReaderLoading />;
  return <ReaderByKind ctx={ctx.data} />;
}

const safeUrl = (url: string | null): string | null => (url && /^https?:\/\//i.test(url) ? url : null);

function ReaderByKind({ ctx }: { ctx: ReaderContext }) {
  const { t } = useT();
  const backTo = `/works/${ctx.work.id}`;
  if (ctx.kind === 'pages') return <PagesReader ctx={ctx} />;
  if (ctx.kind === 'epub') return <EpubReader ctx={ctx} />;
  const external = ctx.kind === 'external' ? safeUrl(ctx.unit.external_url) : null;
  return (
    <ReaderFrame backTo={backTo}>
      <div className="flex max-w-sm flex-col items-start gap-4">
        <p className="text-body">
          {ctx.kind === 'external' ? t('reader.external') : t('reader.unavailable')}
        </p>
        {external ? (
          <ChromeAnchor variant="primary" href={external}>
            {t('reader.external.open')}
          </ChromeAnchor>
        ) : null}
      </div>
    </ReaderFrame>
  );
}

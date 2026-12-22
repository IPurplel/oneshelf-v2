import { Pencil } from 'lucide-react';
import { useState } from 'react';
import { useNavigate, useParams } from 'react-router';
import { Button } from '../../components/Button';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { ShelfSectionNav } from '../organise/ShelfSectionNav';
import { Pending } from '../shelf/Pending';
import { WorkTile } from '../shelf/WorkTile';
import { useSmartItems, useSmartShelf } from './hooks';
import { SmartShelfEditor } from './SmartShelfEditor';

/** /shelf/smart/:shelfId: the saved filter's name and the works it matches now. */
export default function SmartShelfScreen() {
  const { t } = useT();
  const navigate = useNavigate();
  const { shelfId = '' } = useParams();
  const shelf = useSmartShelf(shelfId);
  const items = useSmartItems(shelfId);
  const [editing, setEditing] = useState(false);
  const list = items.data?.items ?? [];

  return (
    <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-5 px-4 py-6 md:px-5 lg:px-8 lg:py-7">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-title-2 font-semibold">
          <bdi>{shelf.data?.name ?? t('smart.title')}</bdi>
        </h1>
        {shelf.data ? (
          <Button icon={Pencil} onClick={() => setEditing(true)}>
            {t('smart.edit')}
          </Button>
        ) : null}
      </div>
      <ShelfSectionNav />

      {shelf.isError || items.isError ? (
        <ErrorState
          error={shelf.error ?? items.error}
          onRetry={() => {
            void shelf.refetch();
            void items.refetch();
          }}
        />
      ) : items.isPending ? (
        <Pending>
          <div
            aria-hidden="true"
            className="grid grid-cols-[repeat(auto-fill,minmax(104px,1fr))] gap-4 lg:grid-cols-[repeat(auto-fill,minmax(152px,1fr))]"
          >
            {Array.from({ length: 6 }, (_, i) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: static placeholders
              <Skeleton key={i} className="aspect-[2/3]" />
            ))}
          </div>
        </Pending>
      ) : list.length === 0 ? (
        <EmptyState title={t('smart.screen.empty.title')} body={t('smart.screen.empty.body')} />
      ) : (
        <>
          <ul className="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(104px,1fr))] gap-x-3 gap-y-5 p-0 lg:grid-cols-[repeat(auto-fill,minmax(152px,1fr))] lg:gap-x-4">
            {list.map(({ work, progress }) => {
              const total = progress.total_units;
              const read = progress.read_units;
              return (
                <li key={work.id}>
                  <WorkTile
                    to={`/works/${work.id}`}
                    title={work.title}
                    coverId={work.cover_id}
                    ribbon={read > 0 && read < total}
                    fraction={total > 0 ? read / total : 0}
                    progressLabel={t('shelf.progress', { read, total })}
                    caption={work.creator ? <bdi>{work.creator}</bdi> : undefined}
                  />
                </li>
              );
            })}
          </ul>
          {items.data?.truncated ? (
            <p className="text-small text-text-muted">{t('smart.screen.truncated', { n: list.length })}</p>
          ) : null}
        </>
      )}

      <SmartShelfEditor
        open={editing}
        onClose={() => setEditing(false)}
        shelf={shelf.data ?? null}
        onDeleted={() => navigate('/shelf/collections')}
      />
    </div>
  );
}

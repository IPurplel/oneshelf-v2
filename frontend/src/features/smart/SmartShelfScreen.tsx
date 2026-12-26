import { Pencil } from 'lucide-react';
import { useState } from 'react';
import { useNavigate, useParams } from 'react-router';
import { BookTile } from '../../components/BookTile';
import { Button } from '../../components/Button';
import { COVER_GRID } from '../../components/coverGrid';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { PageHeader } from '../../components/PageHeader';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { ShelfSectionNav } from '../organise/ShelfSectionNav';
import { Creator } from '../shelf/Creator';
import { Pending } from '../shelf/Pending';
import { useSmartItems, useSmartShelf } from './hooks';
import { SmartShelfEditor } from './SmartShelfEditor';

/** /shelf/smart/:shelfId: the saved filter's name and the works it matches now. */
export default function SmartShelfScreen() {
  const { t, tn } = useT();
  const navigate = useNavigate();
  const { shelfId = '' } = useParams();
  const shelf = useSmartShelf(shelfId);
  const items = useSmartItems(shelfId);
  const [editing, setEditing] = useState(false);
  const list = items.data?.items ?? [];

  return (
    <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-3 px-4 py-4 md:px-5 lg:px-8 lg:py-7">
      <ShelfSectionNav />
      <div className="mt-2 flex flex-col gap-1">
        <PageHeader
          title={<bdi>{shelf.data?.name ?? t('smart.title')}</bdi>}
          actions={
            shelf.data ? (
              <Button icon={Pencil} onClick={() => setEditing(true)}>
                {t('smart.edit')}
              </Button>
            ) : null
          }
        />
        {items.data ? (
          <p className="text-small text-text-muted tabular-nums">
            {items.data.truncated
              ? t('smart.row.truncated', { n: list.length })
              : tn('smart.row.count', list.length)}
          </p>
        ) : null}
      </div>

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
          <div aria-hidden="true" className={COVER_GRID}>
            {Array.from({ length: 6 }, (_, i) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: static placeholders
              <Skeleton key={i} className="aspect-[2/3]" />
            ))}
          </div>
        </Pending>
      ) : list.length === 0 ? (
        <EmptyState
          title={t('smart.screen.empty.title')}
          body={t('smart.screen.empty.body')}
          action={<Button onClick={() => setEditing(true)}>{t('smart.screen.empty.action')}</Button>}
        />
      ) : (
        <>
          <ul className={COVER_GRID}>
            {list.map(({ work, progress }) => {
              const total = progress.total_units;
              const read = progress.read_units;
              return (
                <li key={work.id}>
                  <BookTile
                    to={`/works/${work.id}`}
                    title={work.title}
                    coverId={work.cover_id}
                    fraction={total > 0 ? read / total : 0}
                    progressLabel={t('shelf.progress', { read, total })}
                    caption={work.creator ? <Creator name={work.creator} /> : undefined}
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

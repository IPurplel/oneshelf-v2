import { useQuery } from '@tanstack/react-query';
import { Link, useParams } from 'react-router';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { WorkAnnotations } from '../../api/types';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { unitLabel } from '../reader/unitLabel';
import { AnnotationList, readerLink } from './AnnotationList';
import { useAnnotationMutations } from './annotationsApi';

/** `/works/:workId/annotations`: every bookmark and highlight of the work, grouped per chapter (E90). */
export default function WorkAnnotationsScreen() {
  const { t } = useT();
  const { workId = '' } = useParams();
  const query = useQuery({
    queryKey: keys.annotations.work(workId),
    queryFn: () => api.get<WorkAnnotations>(`/api/works/${workId}/annotations`),
  });
  const mutations = useAnnotationMutations();

  return (
    <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-5 px-4 py-6 md:px-5 lg:px-8 lg:py-7">
      <div className="flex flex-col gap-1">
        <Link
          to={`/works/${workId}`}
          className="inline-flex min-h-11 w-fit items-center text-body underline underline-offset-3"
        >
          {t('annotations.back')}
        </Link>
        <h1 className="text-title-2 font-semibold">{t('annotations.title')}</h1>
      </div>
      {mutations.error ? <ErrorState error={mutations.error} /> : null}
      {query.isError ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : query.isPending ? (
        <div className="flex flex-col gap-3">
          <Skeleton className="h-6 w-40" />
          <Skeleton className="h-16 w-full" />
          <Skeleton className="h-16 w-full" />
        </div>
      ) : query.data.groups.length === 0 ? (
        <EmptyState title={t('annotations.empty.work')} />
      ) : (
        query.data.groups.map((group) => (
          <section key={group.unit.id} aria-labelledby={`g-${group.unit.id}`} className="flex flex-col gap-2">
            <h2 id={`g-${group.unit.id}`} className="border-b border-border pb-1 text-title-3 font-semibold">
              <bdi className="font-read">{unitLabel(group.unit, t)}</bdi>
            </h2>
            <AnnotationList
              bookmarks={group.bookmarks}
              highlights={group.highlights}
              mutations={mutations}
              linkFor={readerLink}
            />
          </section>
        ))
      )}
    </div>
  );
}

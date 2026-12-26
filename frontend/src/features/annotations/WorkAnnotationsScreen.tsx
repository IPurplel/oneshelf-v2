import { useQuery } from '@tanstack/react-query';
import { ChevronLeft } from 'lucide-react';
import { Link, useParams } from 'react-router';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { WorkAnnotations } from '../../api/types';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { PageHeader } from '../../components/PageHeader';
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
          viewTransition
          className="-ms-1 inline-flex min-h-11 w-fit items-center gap-1 text-small text-text-muted no-underline hover:text-text"
        >
          <ChevronLeft aria-hidden="true" size={20} strokeWidth={1.75} className="rtl:-scale-x-100" />
          {t('annotations.back')}
        </Link>
        <PageHeader title={t('annotations.title')} />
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

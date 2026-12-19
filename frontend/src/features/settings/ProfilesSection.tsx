import { useState } from 'react';
import type { Profile } from '../../api/types';
import { Avatar } from '../../components/Avatar';
import { Button } from '../../components/Button';
import { Dialog } from '../../components/Dialog';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { ContentFilterEditor } from './ContentFilterEditor';
import { HiddenSourcesEditor } from './HiddenSourcesEditor';
import { useCreateProfile, useDeleteProfile, useEditProfile, useProfilesList } from './hooks';
import { ProfileForm } from './ProfileForm';

/** Owner-only: list, add, edit, delete, and the per-profile content filter (the owner's own row included). */
export function ProfilesSection() {
  const { t, lang } = useT();
  const list = useProfilesList();
  const create = useCreateProfile();
  const edit = useEditProfile();
  const del = useDeleteProfile();
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Profile | null>(null);
  const [deleting, setDeleting] = useState<Profile | null>(null);
  const [filtering, setFiltering] = useState<Profile | null>(null);
  const [hiding, setHiding] = useState<Profile | null>(null);

  return (
    <div className="flex flex-col gap-4">
      {list.isPending ? (
        <Skeleton className="h-28 w-full" />
      ) : list.isError ? (
        <ErrorState error={list.error} onRetry={() => list.refetch()} />
      ) : (
        <ul className="m-0 list-none border-t border-border p-0">
          {list.data.items.map((p) => (
            <li
              key={p.id}
              className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-border py-3"
            >
              <Avatar profile={p} size="sm" />
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="truncate text-body font-medium">
                  <bdi>{p.name}</bdi>
                </span>
                {p.is_owner ? (
                  <span className="text-caption text-text-muted">{t('settings.profiles.owner')}</span>
                ) : null}
              </span>
              <span className="flex flex-wrap gap-1">
                <Button
                  variant="quiet"
                  size="sm"
                  aria-label={`${t('settings.profiles.filter')}: ${p.name}`}
                  onClick={() => setFiltering(p)}
                >
                  {t('settings.profiles.filter')}
                </Button>
                <Button
                  variant="quiet"
                  size="sm"
                  aria-label={`${t('settings.profiles.sources')}: ${p.name}`}
                  onClick={() => setHiding(p)}
                >
                  {t('settings.profiles.sources')}
                </Button>
                <Button
                  variant="quiet"
                  size="sm"
                  aria-label={`${t('settings.profiles.edit')} ${p.name}`}
                  onClick={() => setEditing(p)}
                >
                  {t('settings.profiles.edit')}
                </Button>
                {p.is_owner ? null : (
                  <Button
                    variant="quiet"
                    size="sm"
                    aria-label={`${t('settings.profiles.delete')} ${p.name}`}
                    onClick={() => setDeleting(p)}
                  >
                    {t('settings.profiles.delete')}
                  </Button>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
      <Button variant="secondary" className="w-fit" onClick={() => setAdding(true)}>
        {t('settings.profiles.add')}
      </Button>

      <Dialog open={adding} onClose={() => setAdding(false)} title={t('settings.profiles.add.title')}>
        {adding ? (
          <ProfileForm
            submitLabel={t('settings.profiles.create')}
            loading={create.isPending}
            defaultLanguage={lang}
            extra={create.isError ? <ErrorState error={create.error} /> : null}
            onCancel={() => setAdding(false)}
            onSubmit={(values) => create.mutate(values, { onSuccess: () => setAdding(false) })}
          />
        ) : null}
      </Dialog>

      <Dialog
        open={editing !== null}
        onClose={() => setEditing(null)}
        title={t('settings.profiles.edit.title', { name: editing?.name ?? '' })}
      >
        {editing ? (
          <ProfileForm
            initial={editing}
            submitLabel={t('settings.profile.save')}
            loading={edit.isPending}
            defaultLanguage={lang}
            extra={edit.isError ? <ErrorState error={edit.error} /> : null}
            onCancel={() => setEditing(null)}
            onSubmit={(values) =>
              edit.mutate({ id: editing.id, body: values }, { onSuccess: () => setEditing(null) })
            }
          />
        ) : null}
      </Dialog>

      <Dialog
        open={deleting !== null}
        onClose={() => setDeleting(null)}
        title={t('settings.profiles.delete.title', { name: deleting?.name ?? '' })}
      >
        <p className="text-body">{t('settings.profiles.delete.body')}</p>
        {del.isError ? <ErrorState error={del.error} /> : null}
        <div className="flex justify-end gap-2">
          <Button variant="quiet" onClick={() => setDeleting(null)}>
            {t('common.cancel')}
          </Button>
          <Button
            variant="danger"
            loading={del.isPending}
            onClick={() => deleting && del.mutate(deleting.id, { onSuccess: () => setDeleting(null) })}
          >
            {t('settings.profiles.delete.confirm')}
          </Button>
        </div>
      </Dialog>

      {hiding ? <HiddenSourcesEditor profile={hiding} open onClose={() => setHiding(null)} /> : null}
      {filtering ? <ContentFilterEditor profile={filtering} open onClose={() => setFiltering(null)} /> : null}
    </div>
  );
}

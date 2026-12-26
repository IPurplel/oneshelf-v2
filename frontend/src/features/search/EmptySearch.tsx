import { ClipboardPaste, X } from 'lucide-react';
import { Link } from 'react-router';
import type { SourceInfo } from '../../api/types';
import { Button } from '../../components/Button';
import { IconButton } from '../../components/IconButton';
import { SectionHeader } from '../../components/SectionHeader';
import { useT } from '../../i18n';

interface Props {
  recent: string[];
  onSearch: (q: string) => void;
  onRemove: (q: string) => void;
  onClear: () => void;
  /** the sites a search asks, in their order */
  sources: SourceInfo[];
  /** those of them whose newest books Discover can show */
  browsable: ReadonlySet<string>;
  linkOnly: SourceInfo[];
  onPaste: () => void;
}

/** Before a search: what this person looked for, where a search goes, and that a link works too. */
export function EmptySearch({
  recent,
  onSearch,
  onRemove,
  onClear,
  sources,
  browsable,
  linkOnly,
  onPaste,
}: Props) {
  const { t, lang } = useT();
  const list = new Intl.ListFormat(lang, { style: 'long', type: 'conjunction' });
  return (
    <div className="os-enter flex flex-col gap-6 lg:gap-7">
      {recent.length > 0 ? (
        <section aria-labelledby="search-recent" className="flex max-w-240 flex-col gap-1">
          <SectionHeader
            id="search-recent"
            title={t('search.recent.title')}
            action={
              <Button variant="quiet" onClick={onClear}>
                {t('search.recent.clear')}
              </Button>
            }
          />
          <ul className="m-0 grid list-none gap-x-8 p-0 lg:grid-cols-2">
            {recent.map((q) => (
              <li key={q} className="flex min-w-0 items-center border-b border-border">
                <button
                  type="button"
                  onClick={() => onSearch(q)}
                  className="os-press min-h-12 min-w-0 flex-1 rounded-control text-start font-read text-lead hover:bg-fill"
                >
                  <bdi className="line-clamp-1">{q}</bdi>
                </button>
                <IconButton
                  label={t('search.recent.remove', { q })}
                  icon={X}
                  tipAtEnd
                  onClick={() => onRemove(q)}
                />
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {sources.length > 0 ? (
        <section aria-labelledby="search-sites" className="flex flex-col gap-3">
          <SectionHeader id="search-sites" title={t('search.sites.title')} count={sources.length} />
          <ul className="m-0 flex list-none flex-wrap gap-2 p-0">
            {sources.map((source) => (
              <li key={source.id} className="min-w-0 max-w-full">
                {browsable.has(source.id) ? (
                  <Link
                    to={`/discover?source=${encodeURIComponent(source.id)}`}
                    viewTransition
                    className="os-press flex min-h-11 items-center rounded-control bg-fill px-3 text-text no-underline hover:bg-fill-strong"
                  >
                    <span dir="auto" className="os-title line-clamp-2 min-w-0 py-1">
                      {source.name}
                    </span>
                  </Link>
                ) : (
                  <span className="flex min-h-11 items-center px-3 text-text-muted">
                    <span dir="auto" className="os-title line-clamp-2 min-w-0 py-1">
                      {source.name}
                    </span>
                  </span>
                )}
              </li>
            ))}
          </ul>
          {browsable.size > 0 ? <p className="text-small text-text-muted">{t('search.sites.note')}</p> : null}
        </section>
      ) : null}
      <div className="flex max-w-prose flex-col items-start gap-3">
        <p className="text-body text-text-muted">{t('search.hint')}</p>
        {linkOnly.length > 0 ? (
          <>
            <LinkOnlyNote sources={linkOnly} list={list} />
            <Button icon={ClipboardPaste} onClick={onPaste}>
              {t('search.linkOnly.paste')}
            </Button>
          </>
        ) : null}
      </div>
    </div>
  );
}

export function LinkOnlyNote({ sources, list }: { sources: SourceInfo[]; list: Intl.ListFormat }) {
  const { tn } = useT();
  return (
    <p className="max-w-prose text-body text-text-muted">
      {tn('search.linkOnly.note', sources.length, {
        sources: list.format(sources.map((s) => `\u2068${s.name}\u2069`)),
      })}
    </p>
  );
}

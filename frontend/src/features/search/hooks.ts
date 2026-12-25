import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { Listing, ProfileSettings, ResolveRequest, ResolveResponse, SourceList } from '../../api/types';

export function useSources() {
  return useQuery({
    queryKey: keys.sources,
    queryFn: ({ signal }) => api.get<SourceList>('/api/sources', { signal }),
  });
}

/** E12: the profile's content languages drive both `lang` and the source order. */
export function useMeSettings(enabled = true) {
  return useQuery({
    queryKey: keys.meSettings,
    queryFn: ({ signal }) => api.get<ProfileSettings>('/api/me/settings', { signal }),
    enabled,
  });
}

const arabicCollections = [
  'rwayati',
  'aldiwan',
  'adab',
  'nashiri',
  'bibalex',
  'samandal',
  'wipocomics',
  'bhwell',
  'ieeewie',
  'starzmanga',
];
const englishCollections = [
  'mangapark',
  'wuxiabox',
  'wuxiaspot',
  'americanlit',
  'hpmor',
  'wanderinginn',
  'worm',
  'scribblehub',
  'honeyfeed',
  'planetebook',
  'paperrepublic',
  'eastweb',
  'humanosphere',
  'globalgrey',
  'charles',
  'jica',
  'yanmar',
];

/** Display order of the sources (DESIGN §7): the profile's first content language decides. */
export function sourceOrder(firstLanguage: string | undefined): string[] {
  return firstLanguage?.toLowerCase().startsWith('ar')
    ? [
        '3asq',
        'mangadex',
        'noorbook',
        'safahat',
        ...arabicCollections,
        'aco',
        'openiti',
        'wikisource',
        'arwikiquote',
        'archive',
        'peppercarrot',
        'positivenegatives',
        'gutenberg',
        'standardebooks',
        'fadedpage',
        'enwikisource',
        'enwikiquote',
        'nasa',
        'freenovels',
        'scp',
        'pgau',
        ...englishCollections,
        'tomorrows',
        'xkcd',
        'grisebouille',
        'mimieunice',
        'sandraandwoo',
        'dieselsweeties',
        'blackjack',
        'revoy',
        'untcomics',
        'webtoon',
        'tapas',
        'scidev',
      ]
    : [
        'mangadex',
        'gutenberg',
        'standardebooks',
        'fadedpage',
        'enwikisource',
        'enwikiquote',
        'archive',
        'nasa',
        'freenovels',
        'scp',
        'pgau',
        ...englishCollections,
        'tomorrows',
        'xkcd',
        'webtoon',
        'tapas',
        'grisebouille',
        'mimieunice',
        'sandraandwoo',
        'dieselsweeties',
        'blackjack',
        'revoy',
        'untcomics',
        'positivenegatives',
        '3asq',
        'noorbook',
        'safahat',
        ...arabicCollections,
        'aco',
        'openiti',
        'wikisource',
        'arwikiquote',
        'peppercarrot',
        'scidev',
      ];
}

/** Words typed in Arabic look for Arabic books, whatever the profile reads first. */
export const isArabicQuery = (q: string): boolean => /[\u0621-\u064a]/.test(q);

/** The languages a listing can be opened in that the profile reads, in the profile's order; the listing's own
 * languages when none of them match. */
export function openLanguages(listing: Listing, profileLanguages: string[]): string[] {
  const offered = listing.languages.map((l) => l.toLowerCase());
  const matched = profileLanguages.filter((l) => offered.includes(l.toLowerCase()));
  return matched.length > 0 ? matched : listing.languages;
}

/** A pasted link goes only to the source whose homepage host it matches (plan P4). */
export function sourceForUrl<S extends { homepage_url: string }>(raw: string, sources: S[]): S | null {
  let host: string;
  try {
    host = new URL(raw).hostname.toLowerCase().replace(/^www\./, '');
  } catch {
    return null;
  }
  return (
    sources.find((s) => {
      try {
        const own = new URL(s.homepage_url).hostname.toLowerCase().replace(/^www\./, '');
        return host === own || host.endsWith(`.${own}`);
      } catch {
        return false;
      }
    }) ?? null
  );
}
export const isUrl = (q: string): boolean => /^https?:\/\//i.test(q.trim());

/** E22, then to the work page. */
export function useResolve() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ replace: _replace, ...body }: ResolveRequest & { replace?: boolean }) =>
      api.post<ResolveResponse>('/api/works/resolve', body),
    onSuccess: (result, { replace = false }) => {
      void queryClient.invalidateQueries({ queryKey: keys.work(result.work_id) });
      navigate(`/works/${result.work_id}`, { replace });
    },
  });
}

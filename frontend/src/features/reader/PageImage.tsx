import { type CSSProperties, type ReactNode, useEffect, useState } from 'react';
import { ApiError, api } from '../../api/client';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { ChromeButton } from './ChromeControls';

interface PageImageProps {
  /** undefined: not requested yet (a placeholder that keeps its size) */
  src: string | undefined;
  alt: string;
  /** the source's name, for a page it has removed */
  source: string;
  /** the page the reader is looking at: fetchpriority="high" (PERF-FRONTEND-002) */
  priority: boolean;
  /** reserved box (width / height) so nothing jumps when the image arrives (PERF-FRONTEND-004) */
  aspect?: number | null;
  /** fill the parent instead of taking its width */
  fill?: boolean;
  onSettled: (ok: boolean, natural?: { width: number; height: number }) => void;
  onRetry: () => void;
  className?: string;
  /** drawn over the image inside the same box (annotation layers) */
  children?: ReactNode;
}

/** One page: the image, or an inline "try again" when it failed, never a blank (DESIGN §9, plan P5). */
export function PageImage({
  src,
  alt,
  source,
  priority,
  aspect,
  fill,
  onSettled,
  onRetry,
  className,
  children,
}: PageImageProps) {
  const { t } = useT();
  // Both belong to one address: a new one (e.g. after a retry) starts clean.
  const [failedSrc, setFailedSrc] = useState<string>();
  const [removedSrc, setRemovedSrc] = useState<string>();
  const failed = src !== undefined && failedSrc === src;
  // An <img> error says nothing about why, so ask once: a page the source has removed will not come back by itself.
  useEffect(() => {
    if (!failedSrc) return;
    const ask = new AbortController();
    api.get(failedSrc, { signal: ask.signal }).catch((error: unknown) => {
      if (error instanceof ApiError && error.code === 'NOT_FOUND') setRemovedSrc(failedSrc);
    });
    return () => ask.abort();
  }, [failedSrc]);
  const style: CSSProperties | undefined = aspect ? { aspectRatio: String(aspect) } : undefined;
  return (
    <div className={cx('relative', fill ? 'size-full' : 'w-full', className)} style={style}>
      {src && !failed ? (
        <img
          src={src}
          alt={alt}
          fetchPriority={priority ? 'high' : 'auto'}
          decoding="async"
          draggable={false}
          className="block size-full select-none object-contain"
          onLoad={(event) =>
            onSettled(true, {
              width: event.currentTarget.naturalWidth,
              height: event.currentTarget.naturalHeight,
            })
          }
          onError={() => {
            setFailedSrc(src);
            onSettled(false);
          }}
        />
      ) : null}
      {src && !failed ? children : null}
      {failed ? (
        <div className="absolute inset-0 flex min-h-40 flex-col items-center justify-center gap-3 p-4 text-center text-reader-chrome-text">
          <p className="text-body">
            {removedSrc === src ? t('reader.page.removed', { source }) : t('reader.page.failed')}
          </p>
          <ChromeButton onClick={onRetry}>{t('reader.page.retry')}</ChromeButton>
        </div>
      ) : null}
    </div>
  );
}

import { type CSSProperties, type ReactNode, useEffect, useState } from 'react';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { ChromeButton } from './ChromeControls';

interface PageImageProps {
  /** undefined: not requested yet (a placeholder that keeps its size) */
  src: string | undefined;
  alt: string;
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
  priority,
  aspect,
  fill,
  onSettled,
  onRetry,
  className,
  children,
}: PageImageProps) {
  const { t } = useT();
  const [failed, setFailed] = useState(false);
  // biome-ignore lint/correctness/useExhaustiveDependencies: a new source (e.g. after a retry) clears the failure
  useEffect(() => setFailed(false), [src]);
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
            setFailed(true);
            onSettled(false);
          }}
        />
      ) : null}
      {src && !failed ? children : null}
      {failed ? (
        <div className="absolute inset-0 flex min-h-40 flex-col items-center justify-center gap-3 p-4 text-center text-reader-chrome-text">
          <p className="text-body">{t('reader.page.failed')}</p>
          <ChromeButton onClick={onRetry}>{t('reader.page.retry')}</ChromeButton>
        </div>
      ) : null}
    </div>
  );
}

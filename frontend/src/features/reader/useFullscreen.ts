import { useEffect, useState } from 'react';

export function toggleFullscreen(): void {
  if (document.fullscreenElement) void document.exitFullscreen?.().catch(() => {});
  else void document.documentElement.requestFullscreen?.().catch(() => {});
}

/** Whether the browser can show the reader full screen (iPhones cannot), and whether it does now. */
export function useFullscreen(): { available: boolean; on: boolean } {
  const [on, setOn] = useState(() => !!document.fullscreenElement);
  useEffect(() => {
    const update = () => setOn(!!document.fullscreenElement);
    document.addEventListener('fullscreenchange', update);
    return () => document.removeEventListener('fullscreenchange', update);
  }, []);
  return { available: document.fullscreenEnabled === true, on };
}

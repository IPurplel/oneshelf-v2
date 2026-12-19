import { useCallback, useEffect, useState } from 'react';

export type ThemeChoice = 'system' | 'light' | 'dark';
const KEY = 'oneshelf.theme';
const QUERY = '(prefers-color-scheme: dark)';

function stored(): ThemeChoice {
  const v = localStorage.getItem(KEY);
  return v === 'light' || v === 'dark' ? v : 'system';
}
const resolve = (choice: ThemeChoice): 'light' | 'dark' =>
  choice === 'system' ? (window.matchMedia(QUERY).matches ? 'dark' : 'light') : choice;

/** `system | light | dark`; writes the resolved value to <html data-theme> (the inline script in index.html does the same before first paint). */
export function useTheme() {
  const [theme, setThemeState] = useState<ThemeChoice>(stored);

  useEffect(() => {
    document.documentElement.dataset.theme = resolve(theme);
    if (theme !== 'system') return;
    const media = window.matchMedia(QUERY);
    const onChange = (e: { matches: boolean }) => {
      document.documentElement.dataset.theme = e.matches ? 'dark' : 'light';
    };
    media.addEventListener('change', onChange);
    return () => media.removeEventListener('change', onChange);
  }, [theme]);

  const setTheme = useCallback((next: ThemeChoice) => {
    if (next === 'system') localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, next);
    setThemeState(next);
  }, []);

  return { theme, setTheme };
}

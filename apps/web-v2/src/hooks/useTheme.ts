import { useEffect, useState } from 'react';
import { load, save } from '@/lib/storage';

export type Theme = 'dark' | 'light';

export function useTheme() {
  const [theme, setTheme] = useState<Theme>(() => load<Theme>('hina.theme', 'dark'));
  useEffect(() => {
    document.documentElement.classList.toggle('light', theme === 'light');
    save('hina.theme', theme);
  }, [theme]);
  return { theme, toggle: () => setTheme((t) => (t === 'dark' ? 'light' : 'dark')) };
}

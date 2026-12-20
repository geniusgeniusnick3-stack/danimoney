/**
 * Read the dashboard's language selection.
 *
 * One shared key: the main dashboard writes `funding-lang` to localStorage and
 * every sub-page reads it here, so a language switch applies everywhere.
 */
'use client';

import { useEffect, useState } from 'react';
import type { Lang } from './i18n-dashboard';

const KEY = 'funding-lang';

export function useDashLang(): Lang {
  const [lang, setLang] = useState<Lang>('zh-TW');
  useEffect(() => {
    try {
      const saved = window.localStorage.getItem(KEY);
      if (saved === 'en' || saved === 'zh-TW' || saved === 'zh-CN') setLang(saved);
    } catch {
      /* Private mode / storage disabled: fall back to the default, never throw */
    }
  }, []);
  return lang;
}

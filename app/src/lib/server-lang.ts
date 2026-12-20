import { cookies } from 'next/headers';
import type { Lang } from './i18n-dashboard';

/**
 * Read the active language on the server.
 *
 * Why a cookie: signed-out and server-rendered pages cannot use React hooks.
 * The client writes the `funding-lang` cookie alongside localStorage whenever
 * the language changes, so both sides always agree.
 */
export async function getServerLang(): Promise<Lang> {
  const c = await cookies();
  const v = c.get('funding-lang')?.value;
  return v === 'en' || 'zh-TW' === v || v === 'zh-CN' ? (v as Lang) : 'zh-TW';
}

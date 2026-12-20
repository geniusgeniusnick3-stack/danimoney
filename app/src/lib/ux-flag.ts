/**
 * UX V1 feature flag for the Danimoney commercial UX revision.
 *
 * Deliberately NOT using the NEXT_PUBLIC_ prefix:
 *    NEXT_PUBLIC_* is inlined at **build time** in Next.js, so changing it would
 *    require a rebuild - which defeats the point of a one-switch rollback.
 *    Reading server-side `UX_V1=1` instead means: edit .env, restart, done.
 *
 * UX_V1=1  -> new layout (brand landing, safety notes, transparent fees)
 * unset / anything else -> previous behaviour, unchanged
 */
export function isUxV1(): boolean {
  return process.env.UX_V1 === '1';
}

/** Brand copy - single source of truth. */
export const BRAND = {
  name: 'Danimoney',
  nameZh: '戴尼瑪尼',
  tagline: {
    en: 'Automated Bitfinex funding management',
    'zh-TW': 'Bitfinex 自動放貸管理系統',
    'zh-CN': 'Bitfinex 自动放贷管理系统',
  },
  disclaimer: {
    en: 'Danimoney is an independent third-party automation tool, not an official Bitfinex product.',
    'zh-TW': 'Danimoney 為獨立第三方自動化管理工具，非 Bitfinex 官方產品。',
    'zh-CN': 'Danimoney 为独立第三方自动化管理工具，非 Bitfinex 官方产品。',
  },
} as const;

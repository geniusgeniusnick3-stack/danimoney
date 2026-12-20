/**
 * Application shell: sidebar + top bar + content area.
 *
 * Layout follows a standard funding-operations dashboard pattern:
 *   .app = grid(238px | 1fr): sidebar on the left, workspace (topbar + content) on the right
 */
'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import SignOutButton from './dashboard/sign-out-button';
import { useDashLang } from '@/lib/use-dash-lang';
import type { Lang } from '@/lib/i18n-dashboard';

export type NavKey = 'dashboard' | 'keys' | 'admin' | 'grid';

const TRI: Record<string, Record<Lang, string>> = {
  connFail: { en: 'Connection failed', 'zh-TW': '連線失敗', 'zh-CN': '连接失败' },
  brandSub: {
    en: 'Non-custodial automated lending',
    'zh-TW': '非託管自動放貸',
    'zh-CN': '非托管自动放贷',
  },
  navAdmin: { en: 'Admin overview', 'zh-TW': '管理總覽', 'zh-CN': '管理总览' },
  navKeys: { en: 'API keys', 'zh-TW': 'API 金鑰', 'zh-CN': 'API 密钥' },
  navAccount: { en: 'My lending account', 'zh-TW': '我的放貸帳戶', 'zh-CN': '我的放贷账户' },
  navGrid: { en: 'Grid trading', 'zh-TW': '交易網格', 'zh-CN': '交易网格' },
  roleOwner: { en: 'Platform owner', 'zh-TW': '平台擁有者', 'zh-CN': '平台拥有者' },
  roleAdmin: { en: 'Admin', 'zh-TW': '管理員', 'zh-CN': '管理员' },
  roleUser: { en: 'User', 'zh-TW': '一般使用者', 'zh-CN': '一般用户' },
  openMenu: { en: 'Open menu', 'zh-TW': '開啟選單', 'zh-CN': '开启菜单' },
  brandBadge: { en: 'Non-custodial', 'zh-TW': '非託管', 'zh-CN': '非托管' },
};

export default function AppShell({
  children,
  active,
  email,
  role,
  stateText,
  stateKind,
  gridEnabled,
}: {
  children: React.ReactNode;
  active: NavKey;
  email: string;
  role: 'owner' | 'admin' | null;
  stateText?: string;
  stateKind?: 'ok' | 'warn' | 'bad' | 'info' | 'dim';
  /** 是否顯示「交易網格」導覽；未提供時向 /api/grid/flag 詢問（旗標關閉就不顯示） */
  gridEnabled?: boolean;
}) {

  const lang = useDashLang();
  const T = (k: keyof typeof TRI): string => TRI[k][lang];
  const Tf = (k: keyof typeof TRI, ...args: (string | number)[]): string =>
    args.reduce<string>((acc, a, i) => acc.replace(`{${i}}`, String(a)), T(k));
  const crumb =
    active === 'admin'
      ? T('navAdmin')
      : active === 'keys'
        ? T('navKeys')
        : active === 'grid'
          ? T('navGrid')
          : T('navAccount');

  const [open, setOpen] = useState(false);

  // 網格導覽是否顯示：由 server 旗標決定（GRID_SAAS_ENABLED），關閉時完全不出現
  const [gridOn, setGridOn] = useState<boolean>(gridEnabled ?? false);
  useEffect(() => {
    if (gridEnabled !== undefined) return;
    let alive = true;
    fetch('/api/grid/flag')
      .then((r) => r.json())
      .then((d) => {
        if (alive) setGridOn(Boolean(d?.enabled));
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [gridEnabled]);

  // Esc 關閉抽屜
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  // 抽屜開著時不要讓背景跟著捲
  useEffect(() => {
    document.body.style.overflow = open ? 'hidden' : '';
    return () => {
      document.body.style.overflow = '';
    };
  }, [open]);

  return (
    <>
    <div className="app">
      <aside className={`sidebar${open ? ' open' : ''}`}>
        <div className="brand">
          <b>Danimoney</b>
            <em style={{ fontStyle: 'normal', fontSize: 11, opacity: 0.75, letterSpacing: '0.08em' }}>戴尼瑪尼</em>
          <span>{T('brandSub')}</span>
        </div>

        <div className="rail-label">Navigation</div>
        <nav className="nav">
          <Link
            href="/dashboard"
            className={active === 'dashboard' ? 'active' : ''}
            onClick={() => setOpen(false)}
          >
            我的放貸帳戶 <small>DASHBOARD</small>
          </Link>
          {gridOn && (
            <Link
              href="/dashboard/grid"
              className={active === 'grid' ? 'active' : ''}
              onClick={() => setOpen(false)}
            >
              {T('navGrid')} <small>GRID</small>
            </Link>
          )}
          <Link
            href="/keys"
            className={active === 'keys' ? 'active' : ''}
            onClick={() => setOpen(false)}
          >
            API 金鑰 <small>KEYS</small>
          </Link>
          {role && (
            <Link
              href="/admin"
              className={active === 'admin' ? 'active' : ''}
              onClick={() => setOpen(false)}
            >
              管理總覽 <small>ADMIN</small>
            </Link>
          )}
        </nav>

        <div className="sidebar-bottom">
          <div style={{ marginBottom: 10 }}>
            <span className={`dot ${role ? 'amber' : 'green'}`} />
            {role ? (role === 'owner' ? T('roleOwner') : T('roleAdmin')) : T('roleUser')}
          </div>
          <div style={{ wordBreak: 'break-all', color: 'var(--dim)' }}>{email}</div>
        </div>
      </aside>

      <div className="workspace">
        <div className="topbar">
          <button
            type="button"
            className="menu-btn"
            aria-label={T('openMenu')}
            aria-expanded={open}
            onClick={() => setOpen((v) => !v)}
          >
            {open ? '✕ CLOSE' : '☰ MENU'}
          </button>
          <div className="crumb">
            Danimoney · <strong>{crumb}</strong>
          </div>
          <div className="top-actions">
            {stateText && <span className={`status ${stateKind ?? ''}`}>{stateText}</span>}
            <span className="tag">{T('brandBadge')}</span>
            <SignOutButton />
          </div>
        </div>

        <div className="content">{children}</div>
      </div>
    </div>

    {/* ⚠️ 遮罩刻意放在 .app 外面：放進去會被當成一個 grid item，
        直接吃掉第二個軌道，把主區擠成 238px 寬 */}
    <div
      className={`nav-scrim${open ? ' open' : ''}`}
      onClick={() => setOpen(false)}
      aria-hidden="true"
    />
    </>
  );
}

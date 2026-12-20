import { headers } from 'next/headers';
import AppShell from '../app-shell';
import { auth } from '@/lib/auth';

/**
 * Preview dashboard.
 *
 * 這個路由存在的理由：節錄裡只有 `AppShell`（側欄＋頂欄）卻沒有任何頁面渲染它，
 * 而 `/` 與登入頁都會導到 `/dashboard`。補上這一頁，節錄才不會一點就 404。
 *
 * 內容刻意保持「示範／唯讀」：沒有任何交易所連線、沒有任何真實金額。
 */
export default async function DashboardPage() {
  const session = await auth.api.getSession({ headers: await headers() });

  return (
    <AppShell
      active="dashboard"
      email={session?.user.email ?? 'preview@danimoney.local'}
      role={null}
      stateText={session ? 'SIGNED IN' : 'PREVIEW'}
      stateKind={session ? 'ok' : 'info'}
    >
      <div className="heading-row">
        <div>
          <h1>Lending account</h1>
          <p>Static excerpt — no exchange connection, no live balances.</p>
        </div>
      </div>

      <div className="panel">
        <div className="panel-head">
          <span className="panel-title">What this excerpt contains</span>
        </div>
        <div className="panel-body">
          <ul style={{ margin: 0, paddingLeft: 18, lineHeight: 1.9, color: 'var(--muted)' }}>
            <li>The application shell (sidebar, mobile drawer, language switch, sign-out button).</li>
            <li>The sign-in screen and its three-locale copy.</li>
            <li>The dashboard i18n dictionaries and the UX flag helper.</li>
          </ul>
        </div>
      </div>

      <div className="panel">
        <div className="panel-head">
          <span className="panel-title">What it deliberately leaves out</span>
        </div>
        <div className="panel-body">
          <ul style={{ margin: 0, paddingLeft: 18, lineHeight: 1.9, color: 'var(--muted)' }}>
            <li>Database schema and the Better Auth server adapter — see <code>src/lib/auth.ts</code>.</li>
            <li>Exchange API calls, funding engine, grid module and admin pages.</li>
            <li>
              The read-only HTML dashboard in the repository root is the part that actually runs —
              open <code>index.html</code> for the working product.
            </li>
          </ul>
        </div>
      </div>
    </AppShell>
  );
}

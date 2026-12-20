'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { authClient } from '@/lib/auth-client';
import { useDashLang } from '@/lib/use-dash-lang';
import type { Lang } from '@/lib/i18n-dashboard';

const TRI: Record<string, Record<Lang, string>> = {
  connFail: { en: 'Connection failed', 'zh-TW': '連線失敗', 'zh-CN': '连接失败' },
  brandSub: {
    en: 'Non-custodial automated lending',
    'zh-TW': '非託管自動放貸',
    'zh-CN': '非托管自动放贷',
  },
  authFail: {
    en: 'Could not complete — please check your details',
    'zh-TW': '無法完成，請確認資料是否正確',
    'zh-CN': '无法完成，请确认资料是否正确',
  },
  signinBtn: { en: 'Sign in', 'zh-TW': '登入', 'zh-CN': '登录' },
  signupBtn: { en: 'Create account', 'zh-TW': '建立帳號', 'zh-CN': '建立账户' },
  processing: { en: 'Processing…', 'zh-TW': '處理中…', 'zh-CN': '处理中…' },
  noAccount: { en: 'No account yet', 'zh-TW': '還沒有帳號', 'zh-CN': '还没有账户' },
  hasAccount: { en: 'Already have an account', 'zh-TW': '已有帳號', 'zh-CN': '已有账户' },
  noWithdraw: {
    en: 'Withdrawal permission is never requested',
    'zh-TW': '絕不接受提款權限',
    'zh-CN': '绝不接受提领权限',
  },
  emailLabel: { en: 'Email', 'zh-TW': '電子郵件', 'zh-CN': '电子邮件' },
  passwordLabel: {
    en: 'Password (at least 12 characters)',
    'zh-TW': '密碼（至少 12 個字元）',
    'zh-CN': '密码（至少 12 个字符）',
  },
};

export default function LoginPage() {

  const lang = useDashLang();
  const T = (k: keyof typeof TRI): string => TRI[k][lang];
  const Tf = (k: keyof typeof TRI, ...args: (string | number)[]): string =>
    args.reduce<string>((acc, a, i) => acc.replace(`{${i}}`, String(a)), T(k));
  const router = useRouter();
  const [mode, setMode] = useState<'signin' | 'signup'>('signin');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      const res =
        mode === 'signin'
          ? await authClient.signIn.email({ email, password })
          : await authClient.signUp.email({ email, password, name: email.split('@')[0] });
      if (res.error) {
        setError(res.error.message || T('authFail'));
        return;
      }
      router.push('/dashboard');
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : T('connFail'));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-wrap">
      <div className="auth-box">
        <div className="auth-head">
          <div className="brand" style={{ padding: 0 }}>
            <b>Danimoney</b>
            <em style={{ fontStyle: 'normal', fontSize: 11, opacity: 0.75, letterSpacing: '0.08em' }}>戴尼瑪尼</em>
            <span>{T('brandSub')}</span>
          </div>
        </div>
        <div className="auth-body">
          <h1 style={{ fontSize: 20, marginBottom: 8 }}>
            {mode === 'signin' ? T('signinBtn') : T('signupBtn')}
          </h1>
          <p className="sub" style={{ fontSize: 12 }}>
            資金與 API 金鑰都留在你自己的 Bitfinex 帳戶。我們只取得放貸所需的最小權限，
            <strong>{T('noWithdraw')}</strong>。
          </p>

          <form onSubmit={onSubmit}>
        <label htmlFor="email">{T('emailLabel')}</label>
        <input
          id="email"
          type="email"
          required
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="you@example.com"
        />

        <label htmlFor="password">{T('passwordLabel')}</label>
        <input
          id="password"
          type="password"
          required
          minLength={12}
          autoComplete={mode === 'signin' ? 'current-password' : 'new-password'}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="••••••••••••"
        />

        {error && <div className="msg bad">{error}</div>}

        <div className="row">
          <button type="submit" disabled={busy}>
            {busy ? T('processing') : mode === 'signin' ? T('signinBtn') : T('signupBtn')}
          </button>
          <button
            type="button"
            className="ghost"
            onClick={() => {
              setMode(mode === 'signin' ? 'signup' : 'signin');
              setError('');
            }}
          >
            {mode === 'signin' ? T('noAccount') : T('hasAccount')}
          </button>
          </div>
        </form>

          <div className="note">
            <a href="/dashboard" style={{ textDecoration: 'underline', fontWeight: 600 }}>
              ← 回儀表板（免登入可看預覽）
            </a>
            <br />
            Google 登入將在服務對外開放時啟用（需要自有網域，這是 Google 的規定）。
            目前測試階段使用電子郵件註冊。
          </div>
        </div>
      </div>
    </div>
  );
}

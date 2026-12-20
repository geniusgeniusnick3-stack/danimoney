/**
 * Server-side auth handle used by the App Router entry point.
 *
 * ⚠️ 節錄版（excerpt）說明，請先讀完再改：
 *
 * 正式部署用的是 Better Auth + Drizzle/Postgres：session 存在 Postgres，
 * `getSession()` 會驗證 cookie 並回傳 `{ user }`。**那一層的 schema 與連線
 * 沒有納入這個作品集節錄**，所以這裡不假裝它在跑：
 *
 *   - 沒有 `DATABASE_URL` 時 → 一律回傳 `null`（等同未登入），
 *     這樣 `/` 會 redirect 到 `/signin`，預覽行為是可預期的。
 *   - 有 `DATABASE_URL` 時 → 直接拋錯，而不是悄悄回 null。
 *     理由是：在這種情況下「看起來登入成功」或「永遠登不進去」都是誤導，
 *     寧可大聲失敗，讓接手的人知道要補上真正的 adapter。
 *
 * 也就是說：這個檔案的責任是「讓節錄能 build、預覽行為誠實」，
 * 不是「提供可用的登入」。
 */

export type SessionLike = {
  user: { id: string; email: string; name?: string | null };
} | null;

type GetSessionArgs = { headers: Headers };

export const auth = {
  api: {
    async getSession(_args: GetSessionArgs): Promise<SessionLike> {
      if (!process.env.DATABASE_URL) return null;
      throw new Error(
        'app/src/lib/auth.ts is the excerpt stub: DATABASE_URL is set but no Better Auth + Drizzle adapter ships in this repository. ' +
          'Wire the real adapter (or unset DATABASE_URL) before running sign-in.',
      );
    },
  },
};

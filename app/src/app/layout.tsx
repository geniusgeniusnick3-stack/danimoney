import type { Metadata, Viewport } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'Danimoney — Automated Funding Operations',
  description: 'Non-custodial automated lending. Funds stay in your own exchange account.',
};

/**
 * Mobile layout adjustments (iOS status bar / safe-area handling).
 *
 * `viewportFit: 'cover'` is required for iOS safe-area insets to resolve:
 * without it `env(safe-area-inset-top)` always returns 0 and the status bar
 * covers the first line of the page.
 *
 * `maximumScale` is left unbounded so users can pinch-zoom small text.
 */
export const viewport: Viewport = {
  width: 'device-width',
  initialScale: 1,
  viewportFit: 'cover',
  themeColor: '#0b0f14',
};

/**
 * The root layout only owns <html>/<body>.
 * The sidebar + top bar shell lives in `app-shell.tsx` and is applied per page,
 * because the sign-in page does not use the shell (it is centred full-bleed).
 */
export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}

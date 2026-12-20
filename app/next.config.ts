import type { NextConfig } from 'next';

const nextConfig: NextConfig = {
  // Keep build output small - the host runs other services too
  // Do not use output:'standalone': this app is started with `next start`,
  // and combining the two produces a warning
  // ("next start does not work with output: standalone").
  poweredByHeader: false,
  typescript: {
    // Type errors must not slip through; tsc checks them separately during build
    ignoreBuildErrors: false,
  },
  // Bind to the local reverse proxy only; never exposed directly
  async headers() {
    return [
      {
        source: '/:path*',
        headers: [
          { key: 'X-Frame-Options', value: 'DENY' },
          { key: 'X-Content-Type-Options', value: 'nosniff' },
          { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
          {
            key: 'Permissions-Policy',
            value: 'camera=(), microphone=(), geolocation=(), interest-cohort=()',
          },
        ],
      },
    ];
  },
};

export default nextConfig;

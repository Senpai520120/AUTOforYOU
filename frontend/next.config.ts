import type { NextConfig } from "next";
import { API_URL } from './lib/config';

const isDev = process.env.NODE_ENV === 'development';

// Derive backend hostname/port from the env var so prod picks up the real domain without any changes here.
const apiUrl = new URL(API_URL);
const apiProtocol = apiUrl.protocol.replace(':', '') as 'http' | 'https';
const apiHostname = apiUrl.hostname;
const apiPort = apiUrl.port; // empty string when default (80/443)

// NEXT_PUBLIC_IMAGE_HOSTS — hosts separated by commas, set at build time. Wide patterns
// (*.amazonaws.com, *.cloudfront.net) and auction hosts are not included by default.
const imageHosts = (process.env.NEXT_PUBLIC_IMAGE_HOSTS ?? '')
  .split(',')
  .map((h) => h.trim().toLowerCase())
  .filter((h) => /^[a-z0-9.-]+$/.test(h) && !h.startsWith('*'));

const nextConfig: NextConfig = {
  // Minimal runtime image without dev dependencies and node_modules (task 7.3, Dockerfile.frontend).
  output: 'standalone',
  // No X-Powered-By: the framework's name only helps to pick an attack (OWASP ZAP).
  poweredByHeader: false,
  async redirects() {
    // 9.37: one page holds the contacts and the form.
    return [{ source: '/contact', destination: '/contacts', permanent: true }];
  },
  async headers() {
    // The password reset token must not get into the Referer when navigating from the page (task 1.7).
    return [
      {
        source: '/password-reset/:path*',
        headers: [{ key: 'Referrer-Policy', value: 'no-referrer' }],
      },
      {
        source: '/email-change/:path*',
        headers: [{ key: 'Referrer-Policy', value: 'no-referrer' }],
      },
    ];
  },
  images: {
    // In dev the Next.js image optimizer fetches from localhost, which resolves
    // to 127.0.0.1 — a private IP blocked by Next.js SSRF protection.
    // dangerouslyAllowLocalIP bypasses that check for dev only; prod is unaffected.
    dangerouslyAllowLocalIP: isDev,

    remotePatterns: [
      // Django backend media — host/port from NEXT_PUBLIC_API_URL
      {
        protocol: apiProtocol,
        hostname: apiHostname,
        ...(apiPort ? { port: apiPort } : {}),
        pathname: '/media/**',
      },
      // Storage hosts for photos (R2/S3 custom domain), only https and specific hosts (task 7.2, 08-C8, 08-S10)
      ...imageHosts.map((hostname) => ({ protocol: 'https' as const, hostname })),
    ],
  },
};

export default nextConfig;

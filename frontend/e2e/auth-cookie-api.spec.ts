/**
 * E2E (API): JWT in httpOnly cookie + CSRF (task 1.3, 23-D20, part of 23-P8).
 * Backend via the request API; browser scenarios of the frontend are in auth-cookie.spec.ts (task 1.4).
 */
import { test, expect } from './fixtures';
import { e2ePassword } from './helpers/password';

const GUEST = { cookies: [], origins: [] };

test.describe('Cookie authentication API', () => {
  test.use({ storageState: GUEST });

  test('login sets httpOnly cookies access and refresh', async ({ request }) => {
    const resp = await request.post('/api/v1/auth/token/', {
      data: { email: 'seller@e2e.test', password: e2ePassword() },
    });
    expect(resp.status()).toBe(200);

    const { cookies } = await request.storageState();
    const access = cookies.find((c) => c.name === 'access');
    const refresh = cookies.find((c) => c.name === 'refresh');
    expect(access?.httpOnly).toBe(true);
    expect(access?.sameSite).toBe('Lax');
    expect(refresh?.httpOnly).toBe(true);
    expect(refresh?.path).toBe('/api/v1/auth/');

    const profile = await request.get('/api/v1/auth/profile/');
    expect(profile.status()).toBe(200);
  });

  test('bypass: POST with cookie without X-CSRFToken → 403', async ({ request }) => {
    const login = await request.post('/api/v1/auth/token/', {
      data: { email: 'seller@e2e.test', password: e2ePassword() },
    });
    expect(login.status()).toBe(200);

    const resp = await request.post('/api/v1/auth/me/trusted-shops/', {
      data: { name: '[E2E] csrf-bypass' },
    });
    expect(resp.status()).toBe(403);
    expect(await resp.text()).toContain('CSRF');
  });
});

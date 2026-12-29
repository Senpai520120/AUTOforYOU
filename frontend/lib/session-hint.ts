/**
 * The «session exists» marker (task 1.4): the cookie `has_session=1` without a token, not httpOnly.
 * The backend sets it together with access/refresh and deletes it together with them
 * (users/cookies.py, AUTH_COOKIE_HINT_NAME). Without the marker the front end does not ask
 * profile and does not do a refresh — a guest does not spend the anonymous request limit.
 */
import { readCookie } from './csrf';

export function hasSessionHint(): boolean {
  return readCookie('has_session') === '1';
}

/**
 * The «sign-in via SSO» marker (task SSO-1): `afy_sso=1`, set by the Keycloak callback
 * (AUTH_COOKIE_SSO_HINT_NAME). After such a user signs out, we lead them to the Keycloak logout,
 * otherwise SSO would let them in again at once.
 */
export function hasSsoHint(): boolean {
  return readCookie('afy_sso') === '1';
}

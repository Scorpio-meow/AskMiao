import { jwtDecode, JwtPayload } from 'jwt-decode';
import { resetSession } from './sessionReset';
const LINK_EMAIL_PATTERN = /^[^\s@]{1,64}@[^\s@]{1,255}$/;
const decodeToken = (token: string): (JwtPayload & { email?: unknown }) | null => {
  try {
    return jwtDecode<JwtPayload & { email?: unknown }>(token);
  } catch (error) {
    console.error('Token 解碼失敗:', error);
    return null;
  }
};
export const isTokenExpired = (token: string, bufferTime: number = 300): boolean => {
  const decoded = decodeToken(token);
  if (!decoded || !decoded.exp) {
    return true;
  }
  const currentTime = Date.now() / 1000;
  return decoded.exp - currentTime < bufferTime;
};
export const tokenOwner = (token: string | null): string | null => (token ? decodeToken(token)?.sub ?? null : null);
export const storedTokenOwner = (): string | null => tokenOwner(localStorage.getItem('access_token'));
export const linkEmail = (token: string): string | null => {
  const email = decodeToken(token)?.email;
  return typeof email === 'string' && LINK_EMAIL_PATTERN.test(email) ? email : null;
};
export const clearAuth = (): void => {
  localStorage.removeItem('access_token');
  localStorage.removeItem('user_info');
  resetSession();
  console.log('[Auth] 已清除認證資訊');
};
export const isSignedOutPage = (): boolean => ['/login', '/register', '/verify-email'].includes(window.location.pathname);
export const followOtherTab = ({ key, oldValue, newValue }: Pick<StorageEvent, 'key' | 'oldValue' | 'newValue'>): void => {
  if (key !== null && key !== 'access_token') return;
  if (key !== null && newValue !== null && tokenOwner(oldValue) === tokenOwner(newValue)) return;
  resetSession();
  if (!isSignedOutPage()) window.location.replace('/login');
  else if (newValue !== null) window.location.reload();
};
if (typeof window !== 'undefined') window.addEventListener('storage', followOtherTab);
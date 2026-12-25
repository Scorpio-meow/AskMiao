import axios, { AxiosError, type InternalAxiosRequestConfig } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { readDashboardCache, writeDashboardCache } from '../pages/Admin/dashboardCache';
import { currentSession, onSessionReset, resetSession } from '../utils/sessionReset';
import { clearAuth, followOtherTab } from '../utils/tokenUtils';
import api from './api';
import authService from './authService';
const token = (sub: string, seconds = 3600): string => {
  const payload = btoa(JSON.stringify({ sub, exp: Math.floor(Date.now() / 1000) + seconds })).replace(/=+$/, '');
  return `header.${payload}.signature`;
};
const user = (id: number) => ({ id, username: `user${id}`, email: `user${id}@example.com` });
const respond = (config: InternalAxiosRequestConfig, data: unknown, status = 200) => ({ data, status, statusText: '', headers: {}, config });
const rejection = (status: number) => {
  const config = { url: '/api/auth/refresh', headers: {} } as InternalAxiosRequestConfig;
  return new AxiosError('失敗', undefined, config, null, respond(config, {}, status));
};
const deferred = <T>() => {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => {
    resolve = done;
  });
  return { promise, resolve };
};
let storage: Map<string, string>;
let replace: ReturnType<typeof vi.fn>;
let fetchMock: ReturnType<typeof vi.fn>;
const revokedTokens = () => fetchMock.mock.calls.map(([url, init]) => {
  expect(url).toMatch(/\/api\/auth\/logout$/);
  expect(init).toMatchObject({ method: 'POST', credentials: 'include' });
  return (init.headers.Authorization as string).replace('Bearer ', '');
});
beforeEach(() => {
  resetSession();
  storage = new Map();
  replace = vi.fn();
  fetchMock = vi.fn().mockImplementation(async () => new Response('{}', { status: 200 }));
  vi.stubGlobal('localStorage', {
    getItem: (key: string) => storage.get(key) ?? null,
    setItem: (key: string, value: string) => storage.set(key, value),
    removeItem: (key: string) => storage.delete(key),
  });
  vi.stubGlobal('window', { location: { pathname: '/chat', replace } });
  vi.stubGlobal('fetch', fetchMock);
  vi.spyOn(console, 'warn').mockImplementation(() => undefined);
  vi.spyOn(console, 'error').mockImplementation(() => undefined);
  vi.spyOn(console, 'log').mockImplementation(() => undefined);
});
afterEach(() => {
  delete api.defaults.adapter;
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.useRealTimers();
});
describe('signing out while requests are in flight', () => {
  it('discards an access token that arrives after signing out', async () => {
    storage.set('access_token', token('7', -60));
    const refresh = deferred<{ data: { access_token: string } }>();
    vi.spyOn(axios, 'post').mockReturnValue(refresh.promise);
    const request = api.get('/chat/conversations');
    await vi.waitFor(() => expect(axios.post).toHaveBeenCalled());
    const oldToken = storage.get('access_token');
    await authService.logout();
    refresh.resolve({ data: { access_token: token('7') } });
    await expect(request).rejects.toThrow('請重新登入');
    expect(storage.has('access_token')).toBe(false);
    expect(revokedTokens()).toEqual([oldToken]);
    expect(replace).not.toHaveBeenCalled();
  });
  it('does not store a profile that arrives after signing out', async () => {
    storage.set('access_token', token('7'));
    const profile = deferred<void>();
    api.defaults.adapter = async (config) => {
      await profile.promise;
      return respond(config, user(7));
    };
    const request = authService.getCurrentUser();
    await Promise.resolve();
    clearAuth();
    storage.set('access_token', token('8'));
    profile.resolve();
    await expect(request).rejects.toThrow('請重新登入');
    expect(storage.has('user_info')).toBe(false);
  });
  it('does not store the profile of an account that is no longer signed in here', async () => {
    storage.set('access_token', token('7'));
    api.defaults.adapter = async (config) => {
      storage.set('access_token', token('8'));
      return respond(config, user(7));
    };
    await expect(authService.getCurrentUser()).rejects.toThrow('請重新登入');
    expect(storage.has('user_info')).toBe(false);
  });
  it('does not resend a rejected request with the next account', async () => {
    storage.set('access_token', token('7'));
    const refresh = vi.spyOn(axios, 'post');
    const adapter = vi.fn(async (config: InternalAxiosRequestConfig) => {
      resetSession();
      storage.set('access_token', token('8'));
      throw new AxiosError('失敗', undefined, config, null, respond(config, {}, 401));
    });
    api.defaults.adapter = adapter;
    await expect(api.post('/chat/x', {})).rejects.toThrow('請重新登入');
    expect(adapter).toHaveBeenCalledTimes(1);
    expect(refresh).not.toHaveBeenCalled();
  });
});
const rejectRequests = () => {
  api.defaults.adapter = async (config) => {
    throw new AxiosError('失敗', undefined, config, null, respond(config, {}, 401));
  };
};
describe('requests sent while a sign-out waits for the server', () => {
  let answer: (response: Response) => void;
  beforeEach(() => {
    const logout = deferred<Response>();
    answer = logout.resolve;
    fetchMock.mockReturnValue(logout.promise);
    rejectRequests();
    vi.spyOn(axios, 'post').mockRejectedValue(rejection(401));
  });
  it.each([[200, true], [500, false]])('leave the reminder to the sign-out button when the server answers %i', async (status, confirmed) => {
    storage.set('access_token', token('7'));
    const signOut = authService.logout();
    await expect(api.get('/chat/conversations')).rejects.toThrow();
    expect(replace).not.toHaveBeenCalled();
    const again = authService.logout();
    answer(new Response('{}', { status }));
    await expect(signOut).resolves.toBe(confirmed);
    await expect(again).resolves.toBe(confirmed);
    await expect(api.get('/chat/conversations')).rejects.toThrow();
    expect(replace).not.toHaveBeenCalled();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
  it('keep the reminder of an automatic sign-out', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout'] });
    storage.set('access_token', token('7'));
    const first = expect(api.get('/a')).rejects.toThrow();
    await vi.runAllTimersAsync();
    expect(storage.has('access_token')).toBe(false);
    await expect(api.get('/b')).rejects.toThrow();
    expect(replace).not.toHaveBeenCalled();
    answer(new Response('{}', { status: 500 }));
    await first;
    await expect(api.get('/c')).rejects.toThrow();
    expect(replace.mock.calls).toEqual([['/login?logout_unconfirmed=1']]);
  });
  it('do not keep the next session from signing out', async () => {
    storage.set('access_token', token('7'));
    const signOut = authService.logout();
    answer(new Response('{}', { status: 200 }));
    await signOut;
    const next = token('8');
    api.defaults.adapter = async (config) => respond(config, { user: user(8), tokens: { access_token: next } });
    await authService.login('user8', 'x');
    await authService.logout();
    expect(storage.has('access_token')).toBe(false);
    expect(revokedTokens()).toHaveLength(2);
    expect(revokedTokens()[1]).toBe(next);
  });
});
describe('failed token refresh', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['setTimeout'] });
  });
  const settle = async (request: Promise<unknown>) => {
    const outcome = expect(request).rejects.toThrow();
    await vi.runAllTimersAsync();
    await outcome;
  };
  it('also signs out on the server', async () => {
    const stored = token('7');
    storage.set('access_token', stored);
    rejectRequests();
    vi.spyOn(axios, 'post').mockRejectedValue(rejection(401));
    await settle(api.get('/chat/conversations'));
    expect(storage.has('access_token')).toBe(false);
    expect(revokedTokens()).toEqual([stored]);
    expect(replace.mock.calls).toEqual([['/login']]);
  });
  it('says so on the sign-in page when the server cannot confirm it', async () => {
    storage.set('access_token', token('7', -60));
    vi.spyOn(axios, 'post').mockRejectedValue(rejection(401));
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch'));
    await settle(Promise.all([api.get('/a'), api.get('/b')]));
    expect(replace.mock.calls).toEqual([['/login?logout_unconfirmed=1']]);
  });
  it.each([500, 503, 429])('keeps the session when the refresh fails with %i', async (status) => {
    const stored = token('7');
    storage.set('access_token', stored);
    rejectRequests();
    vi.spyOn(axios, 'post').mockRejectedValue(rejection(status));
    const session = currentSession();
    await settle(api.get('/chat/conversations'));
    expect(storage.get('access_token')).toBe(stored);
    expect(currentSession()).toBe(session);
    expect(replace).not.toHaveBeenCalled();
    expect(fetchMock).not.toHaveBeenCalled();
  });
  it('uses the token another tab has just obtained', async () => {
    storage.set('access_token', token('7', -60));
    const other = token('7', 7200);
    vi.spyOn(axios, 'post').mockRejectedValue(rejection(401));
    setTimeout(() => storage.set('access_token', other), 300);
    const sent: unknown[] = [];
    api.defaults.adapter = async (config) => {
      sent.push(config.headers.Authorization);
      return respond(config, []);
    };
    const request = api.get('/chat/conversations');
    await vi.runAllTimersAsync();
    await request;
    expect(sent).toEqual([`Bearer ${other}`]);
    expect(fetchMock).not.toHaveBeenCalled();
  });
  it('signs out when the server returns a token of another account', async () => {
    const stored = token('7', -60);
    storage.set('access_token', stored);
    vi.spyOn(axios, 'post').mockResolvedValue({ data: { access_token: token('8') } });
    await settle(api.get('/chat/conversations'));
    expect(storage.has('access_token')).toBe(false);
    expect(revokedTokens()).toEqual([stored]);
    expect(replace.mock.calls).toEqual([['/login']]);
  });
});
describe('other tabs', () => {
  const change = (oldValue: string | null, newValue: string | null, key: string | null = 'access_token') => {
    const reset = vi.fn();
    const stop = onSessionReset(reset);
    followOtherTab({ key, oldValue, newValue });
    stop();
    return reset.mock.calls.length;
  };
  it('listens for sign-outs in other tabs', async () => {
    const addEventListener = vi.fn();
    vi.stubGlobal('window', { location: { pathname: '/chat', replace }, addEventListener });
    vi.resetModules();
    const { followOtherTab: listener } = await import('../utils/tokenUtils');
    expect(addEventListener).toHaveBeenCalledWith('storage', listener);
  });
  it('ends the session here when another tab signs out or changes accounts', () => {
    expect(change(token('7'), null)).toBe(1);
    expect(change(token('7'), token('8'))).toBe(1);
    expect(change(null, null, null)).toBe(1);
    expect(replace.mock.calls).toEqual([['/login'], ['/login'], ['/login']]);
  });
  it('ignores a refreshed token of the same account and unrelated keys', () => {
    expect(change(token('7', -60), token('7'))).toBe(0);
    expect(change('light', 'dark', 'theme')).toBe(0);
    expect(replace).not.toHaveBeenCalled();
  });
  it.each(['/login', '/register', '/verify-email'])('leaves %s alone when another tab signs out, and keeps its place when one signs in', (pathname) => {
    const reload = vi.fn();
    vi.stubGlobal('window', { location: { pathname, replace, reload } });
    expect(change(token('7'), null)).toBe(1);
    expect(reload).not.toHaveBeenCalled();
    expect(change(null, token('8'))).toBe(1);
    expect(reload).toHaveBeenCalledTimes(1);
    expect(replace).not.toHaveBeenCalled();
  });
});
describe('state kept in memory', () => {
  it('is cleared when someone signs in without a sign-out first', async () => {
    const reset = vi.fn();
    const stop = onSessionReset(reset);
    const issued = token('8');
    api.defaults.adapter = async (config) => respond(config, { user: user(8), tokens: { access_token: issued } });
    await expect(authService.login('user8', 'x')).resolves.toMatchObject({ success: true });
    stop();
    expect(reset).toHaveBeenCalledTimes(1);
    expect(storage.get('access_token')).toBe(issued);
  });
  it('drops the admin dashboard data at sign-out', () => {
    writeDashboardCache({ statistics: {}, users: [user(1)], documents: [] });
    expect(readDashboardCache()?.users).toHaveLength(1);
    clearAuth();
    expect(readDashboardCache()).toBeNull();
  });
});
describe('email verification requests', () => {
  const record = (data: unknown) => {
    const sent: InternalAxiosRequestConfig[] = [];
    api.defaults.adapter = async (config) => {
      sent.push(config);
      return respond(config, data);
    };
    return sent;
  };
  it('register without a session, by address or by link', async () => {
    storage.set('access_token', token('7', -60));
    const refresh = vi.spyOn(axios, 'post');
    const sent = record({ user: user(8), tokens: { access_token: token('8') } });
    await authService.requestRegistrationEmail('new@example.com');
    await authService.register({ username: 'user8', password: 'x', token: 'a.b.c' });
    storage.set('access_token', token('7', -60));
    await authService.register({ username: 'user8', password: 'x', email: 'new@example.com' });
    expect(sent.map(({ url, data }) => [url, JSON.parse(data)])).toEqual([
      ['/auth/register/email', { email: 'new@example.com' }],
      ['/auth/register/complete', { username: 'user8', password: 'x', token: 'a.b.c' }],
      ['/auth/register', { username: 'user8', password: 'x', email: 'new@example.com' }],
    ]);
    expect(sent.every(({ headers }) => headers.Authorization === undefined)).toBe(true);
    expect(refresh).not.toHaveBeenCalled();
  });
  it('explain a rejected field in Chinese', async () => {
    api.defaults.adapter = async (config) => {
      throw new AxiosError('失敗', undefined, config, null, respond(config, { detail: [
        { loc: ['body', 'username'], msg: 'String should have at least 3 characters' },
        { loc: ['body', 'password'], msg: 'Value error, 密碼不符合要求' },
      ] }, 422));
    };
    await expect(authService.register({ username: 'ab', password: 'x', token: 'a.b.c' })).resolves.toEqual({
      success: false,
      error: '使用者名稱需為 3–50 個字元，只能包含中文、英文字母、數字、底線（_）與連字號（-）；密碼不符合要求',
    });
  });
  it('store the profile the server returns', async () => {
    storage.set('access_token', token('7'));
    const sent = record({ ...user(7), email_verified: false, verification_sent: true });
    await expect(authService.updateEmail('new@example.com', 'secret')).resolves.toEqual({ user: { ...user(7), email_verified: false }, verificationSent: true });
    expect(JSON.parse(sent[0].data)).toEqual({ email: 'new@example.com', current_password: 'secret' });
    expect(JSON.parse(storage.get('user_info')!)).toEqual({ ...user(7), email_verified: false });
    record({ ...user(7), email: 'new@example.com', email_verified: true });
    await authService.confirmEmail('a.b.c');
    expect(JSON.parse(storage.get('user_info')!)).toMatchObject({ email: 'new@example.com', email_verified: true });
  });
  it('stay on the confirmation page when the session has ended', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout'] });
    vi.stubGlobal('window', { location: { pathname: '/verify-email', replace } });
    storage.set('access_token', token('7'));
    rejectRequests();
    vi.spyOn(axios, 'post').mockRejectedValue(rejection(401));
    const outcome = expect(authService.confirmEmail('a.b.c')).rejects.toThrow();
    await vi.runAllTimersAsync();
    await outcome;
    expect(authService.isAuthenticated()).toBe(false);
    expect(replace).not.toHaveBeenCalled();
  });
});
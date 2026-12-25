import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { Navigate } from 'react-router-dom';
import AuthCard from '../components/AuthCard';
import { Alert, Button } from '../components/ui';
import authService from '../services/authService';
import { mount } from '../testing/fakeHooks';
import VerifyEmailPage, { ConfirmEmail } from './VerifyEmailPage';
const router = vi.hoisted(() => ({ location: { pathname: '/verify-email', hash: '' }, navigate: () => {} }));
vi.mock('react', async (importOriginal) => ({
  ...(await importOriginal()),
  ...(await import('../testing/fakeHooks')).fakeHooks,
}));
vi.mock('react-router-dom', async (importOriginal) => ({
  ...(await importOriginal()),
  useNavigate: () => router.navigate,
  useLocation: () => router.location,
}));
const KEY = 'verify_email_token';
const text = (node) => renderToStaticMarkup(<>{node}</>).replace(/<[^>]+>/g, '');
const alerts = (find) => find(Alert).map(({ props }) => text(props.children));
const button = (find, label) => find(Button).find(({ props }) => props.children === label)?.props;
const failure = (status, detail) => Object.assign(new Error('失敗'), { response: { status, data: { detail } } });
let local;
let session;
const storage = (entries) => ({
  getItem: (key) => entries.get(key) ?? null,
  setItem: (key, value) => entries.set(key, value),
  removeItem: (key) => entries.delete(key),
});
beforeEach(() => {
  local = new Map([['access_token', 'x'], ['user_info', JSON.stringify({ id: 7, username: '小明', email: 'old@example.com' })]]);
  session = new Map();
  router.navigate = vi.fn();
  vi.stubGlobal('localStorage', storage(local));
  vi.stubGlobal('sessionStorage', storage(session));
  vi.stubGlobal('window', { location: { pathname: '/verify-email', search: '' }, history: { state: null, replaceState: vi.fn() }, addEventListener: vi.fn(), removeEventListener: vi.fn() });
  vi.stubGlobal('document', { title: '' });
  vi.spyOn(console, 'error').mockImplementation(() => undefined);
});
afterEach(() => {
  router.location = { pathname: '/verify-email', hash: '' };
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
describe('the link', () => {
  it('leaves the address bar and is still there after signing in', () => {
    router.location = { pathname: '/verify-email', hash: '#token=a.b.c' };
    expect(mount(VerifyEmailPage)(ConfirmEmail)[0].props.token).toBe('a.b.c');
    expect(window.history.replaceState.mock.calls).toEqual([[null, '', '/verify-email']]);
    router.location = { pathname: '/verify-email', hash: '' };
    expect(mount(VerifyEmailPage)(ConfirmEmail)[0].props.token).toBe('a.b.c');
  });
  it('leaves the address bar again when the same link is opened twice in one tab', () => {
    mount(VerifyEmailPage);
    expect(window.history.replaceState).not.toHaveBeenCalled();
    const [event, listener] = window.addEventListener.mock.calls[0];
    expect(event).toBe('hashchange');
    listener();
    expect(window.history.replaceState.mock.calls).toEqual([[null, '', '/verify-email']]);
  });
  it('asks a visitor to sign in and come back', () => {
    local.clear();
    const [redirect] = mount(ConfirmEmail, { token: 'a.b.c' })(Navigate);
    expect(redirect.props).toMatchObject({ to: '/login', replace: true, state: { from: { pathname: '/verify-email' }, notice: { severity: 'info' } } });
  });
  it('is not reported as a failure when there is none, such as after a reload', () => {
    local.clear();
    const find = mount(ConfirmEmail, { token: null });
    expect(find(Navigate)).toEqual([]);
    expect(find(AuthCard)[0].props.title).toBe('確認電子郵件');
    expect(find(Alert)[0].props.severity).toBe('info');
    expect(alerts(find)).toEqual(['目前沒有待確認的電子郵件。如果還沒確認過，請直接開啟驗證信中的連結。']);
  });
});
describe('confirming', () => {
  let confirm;
  let find;
  beforeEach(() => {
    session.set(KEY, 'a.b.c');
    confirm = vi.spyOn(authService, 'confirmEmail').mockResolvedValue({ id: 7, username: '小明', email: 'new@example.com' });
    find = mount(ConfirmEmail, { token: 'a.b.c' });
  });
  it('happens only when the button is pressed, and uses up the link', async () => {
    expect(confirm).not.toHaveBeenCalled();
    expect(find(AuthCard)[0].props.subtitle).toBe('目前登入的帳號：小明');
    await button(find, '確認信箱').onClick();
    expect(confirm.mock.calls).toEqual([['a.b.c']]);
    expect(alerts(find)).toEqual(['你的帳號現在使用 new@example.com。']);
    expect(session.has(KEY)).toBe(false);
  });
  it('drops a link that no longer works and points to a new one', async () => {
    confirm.mockRejectedValue(failure(400, '連結無效或已過期'));
    await button(find, '確認信箱').onClick();
    expect(alerts(find)).toEqual(['連結無效或已過期']);
    expect([find(AuthCard)[0].props.title, find(Alert)[0].props.severity]).toEqual(['無法確認電子郵件', 'error']);
    expect(button(find, '確認信箱')).toBeUndefined();
    expect(session.has(KEY)).toBe(false);
    button(find, '前往個人資料').onClick();
    expect(router.navigate).toHaveBeenCalledWith('/profile', { replace: true });
  });
  it.each([
    [failure(403, '這個連結屬於另一個帳號'), '這個連結屬於另一個帳號'],
    [new Error('Network Error'), '確認失敗，請稍後再試'],
  ])('keeps the link after other failures', async (error, message) => {
    confirm.mockRejectedValue(error);
    await button(find, '確認信箱').onClick();
    expect(alerts(find)).toEqual([message]);
    expect(button(find, '確認信箱').loading).toBe(false);
    expect(session.get(KEY)).toBe('a.b.c');
  });
  it('can continue with another account', async () => {
    vi.spyOn(authService, 'logout').mockImplementation(async () => {
      local.clear();
      return true;
    });
    await button(find, '改用其他帳號登入').onClick();
    expect(find(Navigate)[0].props.state.from).toEqual({ pathname: '/verify-email' });
    expect(session.get(KEY)).toBe('a.b.c');
  });
});
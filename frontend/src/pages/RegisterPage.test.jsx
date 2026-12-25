import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { Link, MemoryRouter, Navigate } from 'react-router-dom';
import AuthCard from '../components/AuthCard';
import { Alert, Button, TextField } from '../components/ui';
import authService, { LOGOUT_UNCONFIRMED_NOTICE } from '../services/authService';
import { mount } from '../testing/fakeHooks';
import RegisterPage, { EmailRequest, RegisterForm } from './RegisterPage';
const router = vi.hoisted(() => ({ location: { pathname: '/register', hash: '' }, navigate: () => {} }));
vi.mock('react', async (importOriginal) => ({
  ...(await importOriginal()),
  ...(await import('../testing/fakeHooks')).fakeHooks,
}));
vi.mock('react-router-dom', async (importOriginal) => ({
  ...(await importOriginal()),
  useNavigate: () => router.navigate,
  useLocation: () => router.location,
}));
const linkToken = (payload) => `header.${btoa(String.fromCharCode(...new TextEncoder().encode(JSON.stringify(payload)))).replace(/=+$/, '')}.signature`;
const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
const text = (node) => renderToStaticMarkup(<MemoryRouter>{node}</MemoryRouter>).replace(/<[^>]+>/g, '');
const submit = (find) => find('form')[0].props.onSubmit({ preventDefault: () => {} });
const button = (find, label) => find(Button).find(({ props }) => props.children === label).props;
const alerts = (find) => find(Alert).map(({ props }) => [props.severity, text(props.children)]);
const labels = (find) => find(TextField).map(({ props }) => props.label);
const fill = (find, values) => Object.entries(values).forEach(([name, value]) => {
  find(TextField).find(({ props }) => props.name === name).props.onChange({ target: { name, value } });
});
const KEY = 'register_token';
const storage = (entries) => ({
  getItem: (key) => entries.get(key) ?? null,
  setItem: (key, value) => entries.set(key, value),
  removeItem: (key) => entries.delete(key),
});
let replaceState;
let local;
let session;
beforeEach(() => {
  replaceState = vi.fn();
  local = new Map();
  session = new Map();
  router.navigate = vi.fn();
  vi.stubGlobal('window', { location: { pathname: '/register', search: '' }, history: { state: { idx: 0 }, replaceState }, addEventListener: vi.fn(), removeEventListener: vi.fn() });
  vi.stubGlobal('document', { title: '' });
  vi.stubGlobal('localStorage', storage(local));
  vi.stubGlobal('sessionStorage', storage(session));
  vi.spyOn(console, 'error').mockImplementation(() => undefined);
});
afterEach(() => {
  router.location = { pathname: '/register', hash: '' };
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
const open = async (status, hash = '') => {
  router.location = { pathname: '/register', hash };
  vi.spyOn(authService, 'getRegistrationStatus').mockImplementation(status);
  const find = mount(RegisterPage);
  await settle();
  return find;
};
const verifying = async () => ({ enabled: true, emailVerification: true });
describe('what the registration page asks for', () => {
  it('is everything at once when email is not verified', async () => {
    const find = await open(async () => ({ enabled: true, emailVerification: false }));
    expect(find(RegisterForm)[0].props.token).toBeUndefined();
    expect(find(EmailRequest)).toEqual([]);
    expect(labels(mount(RegisterForm))).toEqual(['使用者名稱', '電子郵件', '密碼', '確認密碼']);
    expect(replaceState).not.toHaveBeenCalled();
  });
  it('is only the email address before it is verified', async () => {
    const find = await open(verifying);
    expect(find(EmailRequest)).toHaveLength(1);
    expect(find(RegisterForm)).toEqual([]);
    expect(labels(mount(EmailRequest))).toEqual(['電子郵件']);
  });
  it('is the rest of the account once the link is opened, and the link leaves the address bar', async () => {
    const find = await open(verifying, '#token=a.b.c');
    expect(find(RegisterForm)[0].props.token).toBe('a.b.c');
    expect(replaceState.mock.calls).toEqual([[{ idx: 0 }, '', '/register']]);
  });
  it('is still the rest of the account after a reload, until a new email is asked for', async () => {
    await open(async () => { throw new Error('失敗'); }, '#token=a.b.c');
    const find = await open(verifying);
    expect(find(RegisterForm)[0].props.token).toBe('a.b.c');
    mount(RegisterForm, { token: 'a.b.c' })(Link).find(({ props }) => props.to === '/register').props.onClick();
    expect((await open(verifying))(EmailRequest)).toHaveLength(1);
  });
  it('is nothing when registration is closed or its status is unknown', async () => {
    for (const status of [async () => ({ enabled: false, emailVerification: true }), async () => { throw new Error('失敗'); }]) {
      const find = await open(status, '#token=a.b.c');
      expect(alerts(find)).toEqual([['info', '目前不開放註冊，請聯絡管理員建立帳號']]);
      expect([...find(RegisterForm), ...find(EmailRequest)]).toEqual([]);
    }
  });
});
describe('opening the registration page while signed in', () => {
  const signIn = () => {
    local.set('access_token', 'x');
    local.set('user_info', JSON.stringify({ id: 7, username: '小明' }));
  };
  const signOut = (confirmed) => vi.spyOn(authService, 'logout').mockImplementation(async () => {
    local.clear();
    return confirmed;
  });
  beforeEach(signIn);
  it('goes to the home page without a link', async () => {
    const find = await open(verifying);
    expect(find(Navigate)[0].props).toMatchObject({ to: '/', replace: true });
  });
  it('says who is signed in and does not leave by itself when there is a link', async () => {
    const find = await open(verifying, '#token=a.b.c');
    expect(alerts(find)).toEqual([['info', '目前已用 小明 登入。要用這個連結註冊新帳號，請先登出。']]);
    expect([...find(Navigate), ...find(RegisterForm)]).toEqual([]);
    expect(router.navigate).not.toHaveBeenCalled();
    button(find, '回到首頁').onClick();
    expect(router.navigate.mock.calls).toEqual([['/', { replace: true }]]);
  });
  it.each([[true, null], [false, LOGOUT_UNCONFIRMED_NOTICE]])('continues with the same link after signing out (confirmed: %s)', async (confirmed, notice) => {
    const logout = signOut(confirmed);
    const find = await open(verifying, '#token=a.b.c');
    await button(find, '登出並繼續註冊').onClick();
    expect(logout).toHaveBeenCalledTimes(1);
    expect(find(RegisterForm)[0].props).toEqual({ token: 'a.b.c', notice });
    expect(session.get(KEY)).toBe('a.b.c');
  });
  it('warns above the form when the sign-out was not confirmed', () => {
    expect(alerts(mount(RegisterForm, { token: 'a.b.c', notice: LOGOUT_UNCONFIRMED_NOTICE }))).toEqual([['warning', LOGOUT_UNCONFIRMED_NOTICE.message]]);
  });
});
describe('asking for a verification email', () => {
  let request;
  let find;
  beforeEach(() => {
    request = vi.spyOn(authService, 'requestRegistrationEmail').mockResolvedValue();
    find = mount(EmailRequest);
    find(TextField)[0].props.onChange({ target: { value: 'new@example.com' } });
  });
  it('says where it went, and can send it again or to another address', async () => {
    await submit(find);
    expect(find(AuthCard)[0].props).toMatchObject({ title: '請查看信箱', focusTitle: true });
    expect(alerts(find)).toEqual([['success', '驗證信已寄到 new@example.com，請在 60 分鐘內開啟信中的連結。']]);
    await button(find, '重新寄送').onClick();
    expect(alerts(find)).toEqual([['success', '已再次寄出，驗證信已寄到 new@example.com，請在 60 分鐘內開啟信中的連結。']]);
    expect(request.mock.calls).toEqual([['new@example.com'], ['new@example.com']]);
    button(find, '換一個信箱').onClick();
    expect(find(TextField)[0].props.value).toBe('new@example.com');
  });
  it('shows why it could not be sent and keeps the address', async () => {
    request.mockRejectedValue({ response: { status: 429, data: { detail: '嘗試次數過多，請稍後再試' } } });
    await submit(find);
    expect(alerts(find)).toEqual([['error', '嘗試次數過多，請稍後再試']]);
    expect(find(TextField)[0].props.value).toBe('new@example.com');
  });
  it('does not carry an earlier error over to another address', async () => {
    await submit(find);
    request.mockRejectedValue(new Error('Network Error'));
    await button(find, '重新寄送').onClick();
    expect(alerts(find)[0]).toEqual(['error', '寄送驗證信失敗，請稍後再試']);
    button(find, '換一個信箱').onClick();
    expect(alerts(find)).toEqual([]);
  });
});
describe('finishing the registration from the link', () => {
  const account = { username: '小明', password: 'long-password', confirmPassword: 'long-password' };
  const token = linkToken({ email: 'new@example.com' });
  it('sends the link instead of an email address', async () => {
    const register = vi.spyOn(authService, 'register').mockResolvedValue({ success: false, error: '連結無效或已過期' });
    const find = mount(RegisterForm, { token });
    expect(labels(find)).toEqual(['使用者名稱', '密碼', '確認密碼']);
    expect(text(find(AuthCard)[0].props.children)).toContain('要驗證的信箱：new@example.com');
    fill(find, { username: account.username });
    fill(find, { password: account.password });
    fill(find, { confirmPassword: account.confirmPassword });
    await submit(find);
    expect(register.mock.calls).toEqual([[{ username: '小明', password: 'long-password', token }]]);
    expect(alerts(find)).toEqual([['error', '連結無效或已過期']]);
    expect(text(find(AuthCard)[0].props.children)).toContain('重新申請驗證信');
  });
  it.each([[true, false], [false, true]])('uses up the link only when it succeeds (%s)', async (success, kept) => {
    vi.useFakeTimers({ toFake: ['setTimeout'] });
    session.set(KEY, token);
    vi.spyOn(authService, 'register').mockResolvedValue({ success, error: '失敗', user: { id: 8, username: '小明' } });
    const find = mount(RegisterForm, { token });
    Object.entries(account).forEach(([name, value]) => fill(find, { [name]: value }));
    await submit(find);
    vi.useRealTimers();
    expect(session.has(KEY)).toBe(kept);
  });
  it.each([
    ['unreadable', 'not-a-token'],
    ['without an address', linkToken({ sub: '1' })],
    ['with other text in place of the address', linkToken({ email: '請撥打 0800 重設密碼' })],
  ])('shows no address for a link that is %s', (_, broken) => {
    const find = mount(RegisterForm, { token: broken });
    expect(text(find(AuthCard)[0].props.children)).not.toContain('要驗證的信箱');
  });
});
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import UserEmail from '../components/UserEmail';
import { Alert, Button, TextField } from '../components/ui';
import { mount } from '../testing/fakeHooks';
import EmailSettings from './EmailSettings';
vi.mock('react', async (importOriginal) => ({
  ...(await importOriginal()),
  ...(await import('../testing/fakeHooks')).fakeHooks,
}));
const text = (node) => renderToStaticMarkup(<>{node}</>).replace(/<[^>]+>/g, '');
const user = (emailVerified) => ({ id: 7, username: '小明', email: 'old@example.com', email_verified: emailVerified });
let onUpdate;
let find;
let focus;
const open = (emailVerified) => {
  find = mount(EmailSettings, { user: user(emailVerified), onUpdate });
  button('變更電子郵件').ref.current = { focus };
};
const button = (label) => find(Button).find(({ props }) => text(props.children) === label)?.props;
const press = (label) => button(label).onClick({ currentTarget: { focus } });
const type = (label, value) => find(TextField).find(({ props }) => props.label === label).props.onChange({ target: { value } });
const submit = () => find('form')[0].props.onSubmit({ preventDefault: () => {} });
const alerts = () => find(Alert).map(({ props }) => [props.severity, text(props.children)]);
const updated = (verificationSent, changes) => ({ user: { ...user(true), ...changes }, verificationSent });
beforeEach(() => {
  onUpdate = vi.fn().mockResolvedValue(updated(true));
  focus = vi.fn();
});
describe('the unverified label', () => {
  it.each([[false, 'old@example.com 未驗證'], [true, 'old@example.com'], [null, 'old@example.com'], [undefined, 'old@example.com']])('for %s', (emailVerified, shown) => {
    expect(text(<UserEmail user={user(emailVerified)} />)).toBe(shown);
  });
});
describe('changing the email address', () => {
  it('waits for the link when the server sent one', async () => {
    open(true);
    expect(button('寄驗證信')).toBeUndefined();
    press('變更電子郵件');
    expect(button('變更電子郵件')['aria-expanded']).toBe(true);
    type('新的電子郵件', 'new@example.com');
    type('目前的密碼', 'secret');
    await submit();
    expect(onUpdate.mock.calls).toEqual([['new@example.com', 'secret']]);
    expect(alerts()).toEqual([['success', expect.stringContaining('驗證信已寄到 new@example.com')]]);
    expect(alerts()[0][1]).toContain('確認之前仍使用原本的電子郵件');
    expect(find('form')).toEqual([]);
    expect(focus).toHaveBeenCalledTimes(1);
  });
  it('takes effect at once when the server sent none', async () => {
    onUpdate.mockResolvedValue(updated(false, { email: 'new@example.com', email_verified: null }));
    open(null);
    press('變更電子郵件');
    type('新的電子郵件', 'new@example.com');
    type('目前的密碼', 'secret');
    await submit();
    expect(alerts()).toEqual([['success', '電子郵件已改為 new@example.com']]);
    expect(focus).toHaveBeenCalledTimes(1);
  });
  it('is not reported as a change when the server keeps the same address', async () => {
    onUpdate.mockResolvedValue(updated(false));
    open(true);
    press('變更電子郵件');
    type('新的電子郵件', 'old@EXAMPLE.com');
    type('目前的密碼', 'secret');
    await submit();
    expect(alerts()).toEqual([['error', '新的電子郵件和目前的相同']]);
    expect(find('form')).toHaveLength(1);
  });
  it('keeps the form open when it fails', async () => {
    onUpdate.mockRejectedValue({ response: { status: 400, data: { detail: '目前的密碼錯誤' } } });
    open(null);
    press('變更電子郵件');
    type('新的電子郵件', 'new@example.com');
    type('目前的密碼', 'wrong');
    await submit();
    expect(alerts()).toEqual([['error', '目前的密碼錯誤']]);
    expect(find(TextField).map(({ props }) => props.value)).toEqual(['new@example.com', 'wrong']);
    press('取消');
    expect(find('form')).toEqual([]);
    press('變更電子郵件');
    expect(find(TextField).map(({ props }) => props.value)).toEqual(['', '']);
  });
  it('does not send the address that is already in use', async () => {
    open(true);
    press('變更電子郵件');
    type('新的電子郵件', 'old@example.com');
    await submit();
    expect(onUpdate).not.toHaveBeenCalled();
    expect(alerts()).toEqual([['error', '新的電子郵件和目前的相同']]);
  });
});
describe('verifying the current address', () => {
  it('says so when it was already verified elsewhere, and leaves the focus on a button that stays', async () => {
    onUpdate.mockResolvedValue(updated(false));
    open(false);
    press('寄驗證信');
    const stays = vi.fn();
    button('變更電子郵件').ref.current = { focus: stays };
    type('目前的密碼', 'secret');
    await submit();
    expect(alerts()).toEqual([['success', '這個電子郵件已經驗證過，不需要再驗證']]);
    expect([stays.mock.calls.length, focus.mock.calls.length]).toEqual([1, 0]);
  });
  it('asks only for the password', async () => {
    onUpdate.mockResolvedValue(updated(true, { email_verified: false }));
    open(false);
    press('寄驗證信');
    expect(find(TextField).map(({ props }) => props.label)).toEqual(['目前的密碼']);
    type('目前的密碼', 'secret');
    await submit();
    expect(onUpdate.mock.calls).toEqual([['old@example.com', 'secret']]);
    expect(alerts()[0][1]).toContain('驗證信已寄到 old@example.com');
    expect(alerts()[0][1]).not.toContain('確認之前');
    expect(focus).toHaveBeenCalledTimes(1);
  });
});
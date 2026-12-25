import { describe, expect, it } from 'vitest';
import { requestErrorMessage } from './requestErrorMessage';
const rejected = (...detail) => ({ response: { status: 422, data: { detail } } });
describe('rejected fields', () => {
  it.each([
    ['The part after the @-sign is not valid. It should have a period.'],
    ['The part after the @-sign is a special-use or reserved name that cannot be used with email.'],
  ])('explains an email address the server refuses in Chinese', (reason) => {
    const error = rejected({ loc: ['body', 'email'], msg: `value is not a valid email address: ${reason}` });
    expect(requestErrorMessage(error, '寄送失敗')).toBe('請輸入有效的電子郵件地址');
  });
  it('keeps the messages of other fields', () => {
    const error = rejected({ loc: ['body', 'name'], msg: 'Value error, 名稱不能空白' }, { loc: ['body'], msg: '內容有誤' });
    expect(requestErrorMessage(error, '儲存失敗')).toBe('名稱不能空白；內容有誤');
  });
});
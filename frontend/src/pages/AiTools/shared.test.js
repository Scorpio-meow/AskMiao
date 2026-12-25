import { afterEach, describe, expect, it, vi } from 'vitest';
import { describeResult, openInNewTab } from './shared';
const url = 'https://auth.example/authorize';
afterEach(() => {
  vi.unstubAllGlobals();
});
const stubWindow = (tab) => {
  const assign = vi.fn();
  vi.stubGlobal('window', { open: vi.fn(() => tab), location: { assign } });
  return assign;
};
describe('what the server says after a change', () => {
  it('is split into the result and what still needs attention', () => {
    expect(describeResult('成功匯入 1 個新工具，更新 12 個既有工具。')).toEqual({ title: '成功匯入 1 個新工具，更新 12 個既有工具。', followUp: '' });
    expect(describeResult('成功匯入 1 個新工具，更新 1 個既有工具。主機已變更，下列工具原本的憑證已清除，請重新輸入：a。下列工具沿用原本儲存的驗證設定：b。'))
      .toEqual({ title: '成功匯入 1 個新工具，更新 1 個既有工具', followUp: '主機已變更，下列工具原本的憑證已清除，請重新輸入：a。下列工具沿用原本儲存的驗證設定：b。' });
    expect(describeResult('自訂 API 工具更新成功', '天氣')).toEqual({ title: '「天氣」自訂 API 工具更新成功', followUp: '' });
    expect(describeResult('自訂 API 工具建立成功；下列技能的免核准已關閉：report', '天氣'))
      .toEqual({ title: '「天氣」自訂 API 工具建立成功', followUp: '下列技能的免核准已關閉：report' });
  });
});
describe('opening a page in a new tab', () => {
  it('gives the page no access to this one', () => {
    const tab = { opener: {}, location: { href: '' } };
    const assign = stubWindow(tab);
    openInNewTab(url);
    expect(tab.opener).toBeNull();
    expect(tab.location.href).toBe(url);
    expect(assign).not.toHaveBeenCalled();
  });
  it('uses this tab when the browser blocks the new one', () => {
    const assign = stubWindow(null);
    openInNewTab(url);
    expect(assign).toHaveBeenCalledWith(url);
  });
});
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { Alert, ConfirmDialog, Snackbar } from '../../components/ui';
import { apiToolService, chatService, mcpService, skillService } from '../../services/api';
import { mount } from '../../testing/fakeHooks';
import ApiToolFormDialog from './ApiToolFormDialog';
import CustomToolRow from './CustomToolRow';
import AiTools from './index';
import McpServerFormDialog from './McpServerFormDialog';
import McpServerRow from './McpServerRow';
vi.mock('react', async (importOriginal) => ({
  ...(await importOriginal()),
  ...(await import('../../testing/fakeHooks')).fakeHooks,
}));
vi.mock('react-router-dom', () => ({ useNavigate: () => () => {} }));
const server = (id) => ({ id, name: `mcp${id}`, display_name: `伺服器${id}`, transport_type: 'http', url: 'https://mcp.example/mcp', is_enabled: true });
const tool = { id: 5, name: 'weather', display_name: '天氣', description: '', method: 'GET', url: 'https://api.example/w', is_enabled: true };
const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
let find;
let open;
const row = (id) => find(McpServerRow).find(({ props }) => props.server.id === id).props;
const text = ({ props }) => renderToStaticMarkup(<>{props.children}</>).replace(/<[^>]+>/g, '');
const toast = () => text(find(Snackbar)[0].props.children);
const notes = () => find(Alert).filter(({ props }) => props.role === 'note');
beforeEach(async () => {
  open = vi.fn(() => ({ opener: {}, location: { href: '' } }));
  vi.stubGlobal('window', { open, location: { assign: vi.fn() } });
  vi.stubGlobal('document', { title: '' });
  vi.spyOn(console, 'warn').mockImplementation(() => undefined);
  vi.spyOn(chatService, 'getTools').mockResolvedValue({ tools: [] });
  vi.spyOn(apiToolService, 'getTools').mockResolvedValue({ tools: [tool] });
  vi.spyOn(mcpService, 'getServers').mockResolvedValue({ servers: [server(1), server(2)] });
  vi.spyOn(mcpService, 'getPresets').mockResolvedValue({ presets: [] });
  vi.spyOn(skillService, 'getSkills').mockResolvedValue({ skills: [] });
  find = mount(AiTools);
  await settle();
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
describe('results that need attention', () => {
  const save = (message) => {
    find(CustomToolRow)[0].props.onEdit();
    find(ApiToolFormDialog)[0].props.onSaved(message, '天氣');
  };
  it('stay on the page until they are closed', async () => {
    save('自訂 API 工具更新成功；主機已變更，原本的憑證已清除，請重新輸入');
    save('自訂 API 工具更新成功');
    expect(toast()).toBe('「天氣」自訂 API 工具更新成功');
    expect(notes().map(text)).toEqual(['「天氣」自訂 API 工具更新成功主機已變更，原本的憑證已清除，請重新輸入']);
    notes()[0].props.onClose();
    expect(notes()).toEqual([]);
  });
  it('are listed once each', () => {
    save('成功；甲');
    save('成功；乙');
    save('成功；甲');
    expect(notes().map(text)).toEqual(['「天氣」成功乙', '「天氣」成功甲']);
  });
  it('include skills that lost their approval exemption when a tool is deleted', async () => {
    vi.spyOn(apiToolService, 'deleteTool').mockResolvedValue({ message: '自訂 API 工具已成功刪除；下列技能的免核准已關閉，確認後請重新開啟：report' });
    find(CustomToolRow)[0].props.onDelete();
    await find(ConfirmDialog)[0].props.onConfirm();
    expect(notes().map(text)).toEqual(['「天氣」自訂 API 工具已成功刪除下列技能的免核准已關閉，確認後請重新開啟：report']);
  });
});
describe('MCP authorization', () => {
  let waiting;
  const answer = (id) => ({ issuer: `https://issuer${id}.example`, authorization_url: `https://auth${id}.example/a` });
  beforeEach(() => {
    waiting = [];
    vi.spyOn(mcpService, 'startOAuth').mockImplementation(() => new Promise((resolve, reject) => {
      waiting.push({ resolve, reject });
    }));
  });
  const ask = async (id) => {
    row(id).onStartOAuth();
    waiting[waiting.length - 1].resolve(answer(id));
    await settle();
  };
  it('opens the page only after it is confirmed', async () => {
    await ask(1);
    expect(row(1).authorization).toEqual({ serverId: 1, issuer: 'https://issuer1.example', host: 'auth1.example', url: 'https://auth1.example/a' });
    expect(row(2).authorization).toBeNull();
    row(1).onCancelAuthorization();
    expect(row(1).authorization).toBeNull();
    expect(open).not.toHaveBeenCalled();
    await ask(1);
    row(1).onOpenAuthorization();
    expect(open).toHaveBeenCalledTimes(1);
    expect(row(1).authorization).toBeNull();
  });
  it('ignores the answer for a server that is no longer being authorized', async () => {
    row(1).onStartOAuth();
    await ask(2);
    waiting[0].resolve(answer(1));
    await settle();
    expect(row(1).authorization).toBeNull();
    expect(row(2).authorization.host).toBe('auth2.example');
  });
  it('is dropped after a failure or when the server is saved or its grant removed', async () => {
    row(1).onStartOAuth();
    waiting[0].reject(new Error('失敗'));
    await settle();
    expect(row(1).authorization).toBeNull();
    await ask(1);
    row(1).onEdit();
    find(McpServerFormDialog)[0].props.onSaved('MCP 伺服器設定更新成功', '伺服器1');
    expect(row(1).authorization).toBeNull();
    await ask(1);
    vi.spyOn(mcpService, 'revokeOAuth').mockResolvedValue({ server: server(1), message: '已清除 OAuth 授權' });
    await row(1).onRevokeOAuth();
    expect(row(1).authorization).toBeNull();
  });
});
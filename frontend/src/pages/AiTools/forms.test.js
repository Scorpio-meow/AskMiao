import { describe, expect, it } from 'vitest';
import {
  EMPTY_MCP_FORM,
  EMPTY_TOOL_FORM,
  defaultRequiresApproval,
  emptyTestArgs,
  mcpFormToPayload,
  mcpServerChanges,
  mcpServerToForm,
  toolChanges,
  toolFormToPayload,
  toolToForm,
} from './forms';
const MASK = '••••••••';
describe('custom API tool form', () => {
  it('starts empty for a new tool', () => {
    expect(toolToForm(null)).toBe(EMPTY_TOOL_FORM);
  });
  it('round-trips a stored tool and sends the masked token back unchanged', () => {
    const tool = {
      id: 3,
      name: 'get_weather',
      display_name: '天氣',
      description: '查詢天氣',
      method: 'POST',
      url: 'https://api.example.com/weather',
      auth_type: 'bearer',
      auth_config: { token: MASK },
      requires_approval: true,
      timeout: 20,
      parameters_schema: { type: 'object', properties: { city: { type: 'string' } } },
    };
    expect(toolFormToPayload(toolToForm(tool))).toEqual({
      name: 'get_weather',
      display_name: '天氣',
      description: '查詢天氣',
      method: 'POST',
      url: 'https://api.example.com/weather',
      auth_type: 'bearer',
      auth_config: { token: MASK },
      body_content_type: 'application/json',
      requires_approval: true,
      timeout: 20,
      parameters_schema: tool.parameters_schema,
    });
  });
  it('sends only the fields of the selected auth type', () => {
    const form = {
      ...toolToForm({ ...EMPTY_TOOL_FORM, auth_type: 'api_key', auth_config: { key_name: 'X-Key', key_in: 'query', key_value: MASK } }),
      parameters_json: '{}',
    };
    expect(toolFormToPayload(form).auth_config).toEqual({ key_name: 'X-Key', key_in: 'query', key_value: MASK });
    const oauth = { ...form, auth_type: 'oauth2_client_credentials', auth: { ...form.auth, token_url: 'https://auth/token', client_id: 'c', client_secret: 's' } };
    expect(toolFormToPayload(oauth).auth_config).toEqual({ token_url: 'https://auth/token', client_id: 'c', client_secret: 's', scope: '', client_auth: 'basic' });
    expect(toolFormToPayload({ ...form, auth_type: 'none' }).auth_config).toEqual({});
  });
  describe('when editing', () => {
    const tool = {
      ...EMPTY_TOOL_FORM,
      id: 3,
      name: 'get_weather',
      url: 'https://api.example.com/weather',
      auth_type: 'bearer',
      auth_config: { token: MASK },
      requires_approval: false,
      timeout: null,
      parameters_schema: { type: 'object', properties: { city: { type: 'string' } } },
    };
    const edit = (changes) => toolChanges({ ...toolToForm(tool), ...changes }, tool);
    it('sends only what the administrator changed', () => {
      expect(edit({})).toEqual({});
      expect(edit({ timeout: '40' })).toEqual({ timeout: 40 });
      expect(edit({ requires_approval: true })).toEqual({ requires_approval: true });
    });
    it('states the approval setting together with a new method', () => {
      expect(edit({ method: 'POST' })).toEqual({ method: 'POST', requires_approval: false });
    });
    it('sends the credentials together with the address they belong to', () => {
      const url = 'https://other.example.com/weather';
      expect(edit({ url })).toEqual({ url, auth_type: 'bearer', auth_config: { token: MASK } });
      expect(edit({ auth_type: 'none' })).toEqual({ auth_type: 'none', auth_config: {} });
    });
    it('clears credentials that can no longer be read when they are left empty', () => {
      const unreadable = { ...tool, auth_config: null, headers: null, credentials_unreadable: true };
      const cleared = { auth_type: 'bearer', auth_config: { token: '' } };
      expect(toolChanges(toolToForm(unreadable), unreadable)).toEqual({ ...cleared, headers: {} });
      const readableHeaders = { ...unreadable, headers: { Accept: 'text/plain' } };
      expect(toolChanges(toolToForm(readableHeaders), readableHeaders)).toEqual(cleared);
    });
  });
  it('names the field when its JSON is invalid', () => {
    expect(() => toolFormToPayload({ ...EMPTY_TOOL_FORM, parameters_json: '{' })).toThrow('「參數 JSON Schema 定義」不是有效的 JSON');
  });
  it('requires approval by default only for methods that change state', () => {
    expect(['GET', 'head', 'OPTIONS'].map(defaultRequiresApproval)).toEqual([false, false, false]);
    expect(['POST', 'PUT', 'PATCH', 'DELETE'].map(defaultRequiresApproval)).toEqual([true, true, true, true]);
  });
});
describe('MCP server form', () => {
  it('starts empty and requires approval for a new server', () => {
    expect(mcpServerToForm(null)).toBe(EMPTY_MCP_FORM);
    expect(EMPTY_MCP_FORM.requires_approval).toBe(true);
  });
  it('round-trips a stored server', () => {
    const server = {
      name: 'mcp_time',
      display_name: '時間',
      description: '',
      transport_type: 'stdio',
      command: 'uvx',
      args: ['mcp-server-time'],
      env_vars: { TZ: MASK },
      url: '',
      headers: {},
      requires_approval: false,
      timeout: 45,
    };
    expect(mcpFormToPayload(mcpServerToForm(server))).toEqual(server);
  });
  it('sends only what the administrator changed', () => {
    const server = {
      name: 'remote',
      display_name: '遠端',
      description: null,
      transport_type: 'http',
      url: 'https://mcp.example.com/mcp',
      headers: { Authorization: MASK },
      oauth_client: null,
      requires_approval: false,
      timeout: 30,
    };
    const edit = (changes) => mcpServerChanges({ ...mcpServerToForm(server), ...changes }, server);
    expect(edit({})).toEqual({});
    expect(edit({ timeout: '60' })).toEqual({ timeout: 60 });
    expect(edit({ requires_approval: true })).toEqual({ requires_approval: true });
  });
  it('clears credentials that can no longer be read when they are left empty', () => {
    const local = { name: 'local', display_name: '本機', transport_type: 'stdio', command: 'uvx', env_vars: null, headers: null, credentials_unreadable: true };
    expect(mcpServerChanges(mcpServerToForm(local), local)).toEqual({ env_vars: {}, headers: {} });
    const remote = { name: 'remote', display_name: '遠端', transport_type: 'http', url: 'https://mcp.example.com/mcp', headers: { Authorization: MASK }, oauth_client: null, credentials_unreadable: true };
    expect(mcpServerChanges(mcpServerToForm(remote), remote)).toEqual({
      env_vars: {},
      headers: { Authorization: MASK },
      oauth_client: { client_id: '', client_secret: '', scope: '', client_issuer: '' },
    });
  });
  it('names the field when its JSON is invalid', () => {
    expect(() => mcpFormToPayload({ ...EMPTY_MCP_FORM, env_vars_json: '{"a":' })).toThrow('「環境變數設定」不是有效的 JSON');
  });
  it('sends the OAuth client only for HTTP servers and keeps the masked secret', () => {
    const oauthClient = { client_id: 'c', client_secret: MASK, scope: 'read', client_issuer: 'https://auth.example.com' };
    const server = { name: 'remote', display_name: '遠端', transport_type: 'http', url: 'https://mcp.example.com/mcp', oauth_client: oauthClient };
    expect(mcpFormToPayload(mcpServerToForm(server)).oauth_client).toEqual(oauthClient);
  });
});
describe('test dialog arguments', () => {
  it('has one empty field per declared parameter', () => {
    expect(emptyTestArgs({ properties: { city: {}, days: {} } })).toEqual({ city: '', days: '' });
    expect(emptyTestArgs(undefined)).toEqual({});
  });
});
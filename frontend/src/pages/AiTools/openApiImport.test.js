import { describe, expect, it } from 'vitest';
import {
  allEndpointsSelected,
  countSelected,
  defaultApprovedDestinations,
  describeVersion,
  documentOrigin,
  endpointBadge,
  endpointParameterCount,
  endpointTarget,
  importPayload,
  isTokenHostMissing,
  parseSpecArgs,
  selectAllEndpoints,
  selectedEndpoints,
  toggleAllEndpoints,
  tokenDestinations,
} from './openApiImport';
const endpoints = [
  { name: 'get_rate', method: 'GET', path: '/rates', parameters_schema: { properties: { from: {}, to: {} } } },
  { name: 'create_ticket', method: 'POST', path: '/tickets' },
  { name: 'book_trip', kind: 'workflow', method: 'POST', steps_count: 2, step_targets: ['searchFlights', 'bookFlight'] },
];
describe('parse request', () => {
  it('sends an empty base URL as undefined and a trimmed overlay as a one-item list', () => {
    expect(parseSpecArgs('openapi: 3.2.0', '', '  overlay: 1.0.0  ')).toEqual(['openapi: 3.2.0', undefined, ['overlay: 1.0.0']]);
    expect(parseSpecArgs('https://api.example.com/openapi.json', 'https://api.example.com', '   ')).toEqual([
      'https://api.example.com/openapi.json',
      'https://api.example.com',
      [],
    ]);
  });
  it('names the version with the document version when the backend returns it', () => {
    expect(describeVersion({ version: 'openapi_3.2', spec_version: '3.2.0' })).toBe('OpenAPI 3.2（3.2.0）');
    expect(describeVersion({ version: 'arazzo_1.1' })).toBe('Arazzo 1.1');
    expect(describeVersion({ version: 'unknown_9' })).toBe('unknown_9');
  });
});
describe('endpoint selection', () => {
  it('selects every endpoint after parsing', () => {
    const selected = selectAllEndpoints(endpoints, true);
    expect(selected).toEqual({ get_rate: true, create_ticket: true, book_trip: true });
    expect(countSelected(selected)).toBe(3);
    expect(allEndpointsSelected(selected)).toBe(true);
  });
  it('clears everything when all are selected and selects everything otherwise', () => {
    expect(toggleAllEndpoints(selectAllEndpoints(endpoints, true), endpoints)).toEqual({ get_rate: false, create_ticket: false, book_trip: false });
    expect(toggleAllEndpoints({ get_rate: true, create_ticket: false, book_trip: false }, endpoints)).toEqual({ get_rate: true, create_ticket: true, book_trip: true });
  });
  it('imports the selected endpoints in document order', () => {
    expect(selectedEndpoints(endpoints, { book_trip: true, get_rate: true, create_ticket: false }).map((ep) => ep.name)).toEqual(['get_rate', 'book_trip']);
  });
});
describe('import request', () => {
  it('uses the global token as a bearer credential', () => {
    expect(importPayload({
      tools: [endpoints[0]],
      parseResult: { base_url: 'https://api.example.com' },
      defaultBaseUrl: '',
      globalAuthToken: 'secret',
      approvedDestinations: ['https://api.example.com'],
    })).toEqual({
      tools: [{ ...endpoints[0], auth_type: 'bearer', auth_config: { token: 'secret' } }],
      global_base_url: 'https://api.example.com',
      global_auth_type: 'none',
      global_auth_config: {},
    });
  });
  it('sends the global token only to approved hosts', () => {
    const parseResult = { base_url: 'https://api.example.com/v1' };
    const tools = [
      { name: 'same', base_url: 'https://api.example.com/v2', auth_type: 'bearer', auth_config: { scheme: 'bearer' } },
      { name: 'other', base_url: 'https://other.example', auth_type: 'none' },
      { name: 'disguised', base_url: 'https://api.example.com@other.example' },
      { name: 'backslash', base_url: 'https://api.example.com\\x.other.example/v1' },
      { name: 'other_port', base_url: 'https://api.example.com:8443' },
      { name: 'keyed', base_url: 'https://api.example.com', auth_type: 'api_key' },
      { name: 'flow', kind: 'workflow', step_targets: ['GET api.example.com', 'POST other.example'] },
      { name: 'empty_flow', kind: 'workflow', step_targets: [] },
    ];
    const recipients = (approvedDestinations) => {
      const payload = importPayload({ tools, parseResult, defaultBaseUrl: '', globalAuthToken: 'secret', approvedDestinations });
      expect(payload).toMatchObject({ global_auth_type: 'none', global_auth_config: {} });
      return payload.tools.filter((tool) => tool.auth_config?.token).map((tool) => tool.name);
    };
    const mainOrigin = documentOrigin(parseResult, '');
    expect(mainOrigin).toBe('https://api.example.com');
    expect(recipients([mainOrigin])).toEqual(['same']);
    expect(recipients([mainOrigin, 'https://other.example'])).toEqual(['same', 'other', 'disguised']);
    expect(recipients([mainOrigin, 'api.example.com'])).toEqual(['same']);
    expect(recipients(['api.example.com', 'other.example'])).toEqual(['flow']);
    expect(tokenDestinations(tools, mainOrigin)).toEqual([
      'https://api.example.com', 'https://other.example', 'https://api.example.com\\x.other.example/v1', 'https://api.example.com:8443', 'api.example.com', 'other.example',
    ]);
  });
  it('approves only the server of the document at first', () => {
    expect(defaultApprovedDestinations({ base_url: 'https://api.example.com/v1' }, '')).toEqual(['https://api.example.com']);
    expect(defaultApprovedDestinations({ base_url: '' }, 'https://typed.example.com/v1')).toEqual(['https://typed.example.com']);
    expect(defaultApprovedDestinations({ base_url: '' }, '')).toEqual([]);
  });
  it('asks for a host only when there is one to choose', () => {
    const hosts = ['https://api.example.com'];
    expect(isTokenHostMissing('secret', hosts, [])).toBe(true);
    expect(isTokenHostMissing('secret', hosts, hosts)).toBe(false);
    expect(isTokenHostMissing('', hosts, [])).toBe(false);
    expect(isTokenHostMissing('secret', [], [])).toBe(false);
    const tools = [{ name: 'keyed', base_url: hosts[0], auth_type: 'api_key', auth_config: { key_name: 'X-Key' } }];
    expect(tokenDestinations(tools, hosts[0])).toEqual([]);
    expect(importPayload({ tools, parseResult: { base_url: hosts[0] }, defaultBaseUrl: '', globalAuthToken: 'secret', approvedDestinations: hosts }).tools).toEqual(tools);
  });
  it('falls back to the typed base URL and sends no credential without a token', () => {
    expect(importPayload({ tools: [], parseResult: { base_url: '' }, defaultBaseUrl: 'https://override.example.com', globalAuthToken: '' })).toEqual({
      tools: [],
      global_base_url: 'https://override.example.com',
      global_auth_type: 'none',
      global_auth_config: {},
    });
  });
});
describe('endpoint rows', () => {
  it('shows a workflow by its steps and an operation by its path', () => {
    expect(endpointBadge(endpoints[2])).toBe('工作流程');
    expect(endpointTarget(endpoints[2])).toBe('2 個步驟：searchFlights、bookFlight');
    expect(endpointTarget({ kind: 'workflow', steps_count: 1 })).toBe('1 個步驟');
    expect(endpointBadge(endpoints[0])).toBe('GET');
    expect(endpointTarget(endpoints[0])).toBe('/rates');
  });
  it('counts declared parameters', () => {
    expect(endpointParameterCount(endpoints[0])).toBe(2);
    expect(endpointParameterCount(endpoints[1])).toBe(0);
  });
});
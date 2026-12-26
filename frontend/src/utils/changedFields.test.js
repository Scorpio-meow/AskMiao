import { describe, expect, it } from 'vitest';
import { connectionPayload } from '../components/LlmConnections/connectionPayload';
import { changedFields } from './changedFields';
describe('user edits', () => {
  const user = { id: 5, username: 'amy', email: 'amy@example.com', is_active: true, is_admin: true, role: 'admin' };
  const form = { username: 'amy', email: 'amy@example.com', is_active: true, is_admin: true };
  it('sends only what the administrator changed', () => {
    expect(changedFields({ ...form, email: 'new@example.com' }, user)).toEqual({ email: 'new@example.com' });
    expect(changedFields({ ...form, is_active: false }, user)).toEqual({ is_active: false });
    expect(changedFields(form, user)).toEqual({});
  });
});
describe('API connection payload', () => {
  const preset = { provider: 'openai', uses_max_output_tokens: false };
  const connection = {
    id: 3,
    name: '共用',
    provider: 'openai',
    api_base: 'https://api.example.com/v1',
    models: ['a', 'b'],
    max_output_tokens: null,
    has_api_key: true,
    allowed_user_ids: [4, 9],
  };
  const form = {
    name: '共用',
    provider: 'openai',
    api_base: 'https://api.example.com/v1',
    api_key: '',
    models: 'a\nb',
    max_output_tokens: '',
    restricted: true,
    selected: new Set([9, 4]),
  };
  const payload = (changes, current = connection, options = {}) =>
    connectionPayload({ ...form, ...changes }, { connection: current, shared: true, preset, ...options });
  it('leaves the access list out of an unrelated edit', () => {
    expect(payload({ name: '改名' })).toEqual({ name: '改名' });
    expect(payload({ name: '改名', restricted: false, selected: new Set() }, { ...connection, allowed_user_ids: null })).toEqual({ name: '改名' });
  });
  it('sends the access list when the administrator changed it', () => {
    expect(payload({ selected: new Set([4]) })).toEqual({ allowed_user_ids: [4] });
    expect(payload({ restricted: false })).toEqual({ allowed_user_ids: [] });
    expect(payload({ restricted: false, selected: new Set() }, { ...connection, allowed_user_ids: [] })).toEqual({ allowed_user_ids: [] });
    expect(payload({}, { ...connection, allowed_user_ids: null })).toEqual({ allowed_user_ids: [4, 9] });
  });
  it('sends a new key together with the address it was entered for', () => {
    expect(payload({ api_key: 'new' })).toEqual({ provider: 'openai', api_base: 'https://api.example.com/v1', api_key: 'new' });
  });
  it('clears the output limit only when the stored one no longer applies', () => {
    expect(payload({}, { ...connection, max_output_tokens: 512 })).toEqual({ max_output_tokens: null });
    expect(payload({ max_output_tokens: '512' }, { ...connection, max_output_tokens: 512 }, { preset: { ...preset, uses_max_output_tokens: true } })).toEqual({});
  });
  it('leaves out the reasoning effort only where the provider allows it', () => {
    const stored = { ...connection, omit_reasoning_effort: false };
    const canOmit = { preset: { ...preset, can_omit_reasoning_effort: true } };
    expect(payload({ omit_reasoning_effort: true }, stored, canOmit)).toEqual({ omit_reasoning_effort: true });
    expect(payload({ omit_reasoning_effort: true }, stored, { preset: { ...preset, can_omit_reasoning_effort: false } })).toEqual({});
  });
  it('sends everything for a new connection', () => {
    expect(payload({ api_key: 'k' }, null)).toEqual({
      name: '共用',
      provider: 'openai',
      api_base: 'https://api.example.com/v1',
      models: ['a', 'b'],
      max_output_tokens: null,
      api_key: 'k',
      allowed_user_ids: [4, 9],
    });
    expect(payload({}, null, { shared: false })).not.toHaveProperty('allowed_user_ids');
  });
});
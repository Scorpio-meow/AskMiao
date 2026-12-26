import type { InternalAxiosRequestConfig } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import api from './api';
import { requireUnchangedConnections, sameAccess, updateSharedConnection, updateSkillAccess } from './accessUpdates';
let latest: unknown;
let sent: [string | undefined, unknown][];
beforeEach(() => {
  sent = [];
  vi.stubGlobal('localStorage', { getItem: () => null, setItem: () => undefined, removeItem: () => undefined });
  api.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
    if (config.method !== 'get') sent.push([config.url, JSON.parse(config.data)]);
    return { data: config.method === 'get' ? latest : {}, status: 200, statusText: '', headers: {}, config };
  };
});
afterEach(() => {
  delete api.defaults.adapter;
  vi.unstubAllGlobals();
});
const CHANGED = '其他人剛改過這份使用權限';
describe('access lists', () => {
  it('tell everyone apart from nobody and ignore the order', () => {
    expect(sameAccess(null, [])).toBe(false);
    expect(sameAccess([9, 4], [4, 9])).toBe(true);
    expect(sameAccess(null, null)).toBe(true);
  });
});
describe('skill access', () => {
  const skill = { id: 3, allowed_user_ids: null };
  it('is not sent when the administrator changed nothing', async () => {
    latest = { skill: { allowed_user_ids: [4] } };
    await expect(updateSkillAccess(skill, null)).resolves.toBe(false);
    expect(sent).toEqual([]);
  });
  it('is not sent when someone else changed it in the meantime', async () => {
    latest = { skill: { allowed_user_ids: [4] } };
    await expect(updateSkillAccess(skill, [9])).rejects.toThrow(CHANGED);
    expect(sent).toEqual([]);
  });
  it('is sent when it is still what the dialog showed', async () => {
    latest = { skill: { allowed_user_ids: [9, 4] } };
    await expect(updateSkillAccess({ id: 3, allowed_user_ids: [4, 9] }, null)).resolves.toBe(true);
    expect(sent).toEqual([['/skills/3/settings', { allowed_user_ids: [] }]]);
  });
});
describe('shared connection access', () => {
  const connection = { id: 3, allowed_user_ids: [4, 9] };
  it('does not bring back an account that was removed in the meantime', async () => {
    latest = { connections: [{ id: 3, allowed_user_ids: [4] }] };
    await expect(updateSharedConnection(connection, { allowed_user_ids: [4, 9, 12] })).rejects.toThrow(CHANGED);
    expect(sent).toEqual([]);
  });
  it('is sent when it is still what the dialog showed', async () => {
    latest = { connections: [{ id: 3, allowed_user_ids: [4, 9] }] };
    await updateSharedConnection(connection, { allowed_user_ids: [4, 9, 12] });
    expect(sent).toEqual([['/admin/llm-connections/3', { allowed_user_ids: [4, 9, 12] }]]);
  });
  it('does not get in the way of other edits', async () => {
    latest = { connections: [{ id: 3, allowed_user_ids: [4] }] };
    await updateSharedConnection(connection, { name: '改名' });
    expect(sent).toEqual([['/admin/llm-connections/3', { name: '改名' }]]);
  });
});
describe('connections of one account', () => {
  const connection = (id: number, allowed: boolean, all_users = false) => ({ id, name: `c${id}`, provider: 'openai', scope: 'shared' as const, models: [], omit_reasoning_effort: false, allowed, all_users });
  const opened = { personal: [], shared: [connection(1, true), connection(2, false), connection(3, true, true)] };
  it('are not saved over a change made in the meantime', async () => {
    latest = { personal: [], shared: [connection(1, false), connection(2, false), connection(3, true, true)] };
    await expect(requireUnchangedConnections(9, opened)).rejects.toThrow(CHANGED);
    latest = { personal: [], shared: [connection(2, false), connection(1, true)] };
    await expect(requireUnchangedConnections(9, opened)).resolves.toBeUndefined();
  });
});
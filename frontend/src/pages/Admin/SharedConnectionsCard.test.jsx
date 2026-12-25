import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import ConnectionFormDialog from '../../components/LlmConnections/ConnectionFormDialog';
import ConnectionList from '../../components/LlmConnections/ConnectionList';
import { Alert, Button } from '../../components/ui';
import { llmConnectionService } from '../../services/api';
import { mount } from '../../testing/fakeHooks';
import SharedConnectionsCard from './SharedConnectionsCard';
vi.mock('react', async (importOriginal) => ({
  ...(await importOriginal()),
  ...(await import('../../testing/fakeHooks')).fakeHooks,
}));
vi.mock('../../hooks/useLlmProviders', () => ({ useLlmProviders: () => [{ provider: 'openai', models: [] }], providerLabel: () => '' }));
const connections = [1, 2].map((id) => ({ id, name: `連線${id}`, provider: 'openai', models: [], allowed_user_ids: null }));
const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
let answers;
let find;
const list = () => find(ConnectionList)[0].props;
const dialogs = () => find(ConnectionFormDialog).map(({ key, props }) => [key, props.connection?.id]);
const addNew = () => find(Button).find(({ props }) => props.children === '新增共用連線').props.onClick();
beforeEach(async () => {
  answers = [];
  const load = vi.spyOn(llmConnectionService, 'getShared').mockResolvedValue(connections);
  find = mount(SharedConnectionsCard, { users: [], refreshKey: 0, onConnectionsChanged: () => {} });
  await settle();
  load.mockImplementation(() => new Promise((resolve, reject) => {
    answers.push({ resolve, reject });
  }));
});
afterEach(() => {
  vi.restoreAllMocks();
});
describe('editing a shared connection', () => {
  it('shows that the connection is being loaded and then opens it', async () => {
    list().onEdit(connections[0]);
    expect(list().loadingId).toBe(1);
    expect(dialogs()).toEqual([]);
    answers[0].resolve(connections);
    await settle();
    expect(list().loadingId).toBeUndefined();
    expect(dialogs()).toEqual([['1', 1]]);
  });
  it('does not change the target of a dialog that was opened in the meantime', async () => {
    list().onEdit(connections[0]);
    addNew();
    answers[0].resolve(connections);
    await settle();
    expect(dialogs()).toEqual([['new', undefined]]);
  });
  it('opens the connection that was chosen last', async () => {
    list().onEdit(connections[0]);
    list().onEdit(connections[1]);
    answers[1].resolve(connections);
    await settle();
    answers[0].resolve(connections);
    await settle();
    expect(dialogs()).toEqual([['2', 2]]);
  });
  it('can be tried again after a failure', async () => {
    list().onEdit(connections[0]);
    answers[0].reject(new Error('失敗'));
    await settle();
    expect(list().loadingId).toBeUndefined();
    expect(find(Alert)[0].props.children).toContain('連線1');
  });
});
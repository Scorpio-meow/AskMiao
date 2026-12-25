import { afterEach, describe, expect, it, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { mcpService } from '../../services/api';
import McpServerFormDialog from './McpServerFormDialog';
let submit;
vi.mock('../../components/ui', async (importOriginal) => ({
  ...(await importOriginal()),
  Dialog: ({ children }) => <div>{children}</div>,
  DialogForm: ({ onSubmit, children }) => {
    submit = onSubmit;
    return <form>{children}</form>;
  },
}));
afterEach(() => {
  vi.restoreAllMocks();
});
describe('MCP server form', () => {
  it('passes on what the server says about the new MCP server', async () => {
    const message = 'MCP 伺服器建立成功；另有 3 項工具因超過上限或定義不合規則而略過';
    vi.spyOn(mcpService, 'createServer').mockResolvedValue({ status: 'success', message, server: {} });
    const onSaved = vi.fn();
    renderToStaticMarkup(<McpServerFormDialog server={null} presets={[]} onClose={() => {}} onSaved={onSaved} />);
    await submit({ preventDefault: () => {} });
    expect(onSaved.mock.calls).toEqual([[message, '']]);
  });
});
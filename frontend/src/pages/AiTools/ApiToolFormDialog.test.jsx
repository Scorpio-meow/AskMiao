import { afterEach, describe, expect, it, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { apiToolService } from '../../services/api';
import ApiToolFormDialog from './ApiToolFormDialog';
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
describe('API tool form', () => {
  it('passes on what the server says about the new tool', async () => {
    const message = '自訂 API 工具建立成功；下列技能的免核准已關閉，確認後請重新開啟：report';
    vi.spyOn(apiToolService, 'createTool').mockResolvedValue({ status: 'success', message, tool: {} });
    const onSaved = vi.fn();
    renderToStaticMarkup(<ApiToolFormDialog tool={null} onClose={() => {}} onSaved={onSaved} />);
    await submit({ preventDefault: () => {} });
    expect(onSaved.mock.calls).toEqual([[message, '']]);
  });
});
import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import McpToolChanges from './McpToolChanges';
const none = { added: [], removed: [], changed: [] };
const result = (changes, approvalReset = false, others = {}) => ({
  server: { display_name: '行事曆' },
  tool_changes: { ...none, ...changes },
  resource_changes: none,
  prompt_changes: none,
  approval_reset: approvalReset,
  ...others,
});
describe('MCP tool changes', () => {
  it('lists what changed and says that approval is required again', () => {
    const html = renderToStaticMarkup(
      <McpToolChanges
        result={result({
          added: ['create_event'],
          removed: ['old_event'],
          changed: [{ name: 'list_events', before: { description: '列出活動' }, after: { description: '列出\u200B活動並<b>寄出</b>' } }],
        }, true)}
        onClose={() => {}}
      />,
    );
    expect(html).toContain('role="alert"');
    expect(html).toContain('已恢復為呼叫前需要核准');
    expect(html).toContain('新增：create_event');
    expect(html).toContain('移除：old_event');
    expect(html).toContain('修改：list_events（說明）');
    expect(html).toContain('>列出活動<');
    expect(html).toContain('列出⟦U+200B⟧活動並&lt;b&gt;寄出&lt;/b&gt;');
  });
  it('lists changed resources and prompts when the tools are the same', () => {
    const html = renderToStaticMarkup(
      <McpToolChanges
        result={result({}, true, {
          resource_changes: {
            added: ['file:///new'],
            removed: [],
            changed: [{ uri: 'file:///rules', before: { name: '規則' }, after: { name: '新\u200B規則' } }],
          },
          prompt_changes: {
            added: [],
            removed: ['old_prompt'],
            changed: [{ name: 'summary', before: { arguments: [] }, after: { arguments: [{ name: 'topic', required: true }] } }],
          },
        })}
        onClose={() => {}}
      />,
    );
    expect(html).toContain('已恢復為呼叫前需要核准');
    expect(html).toContain('resource 新增：file:///new');
    expect(html).toContain('resource 修改：file:///rules（名稱）');
    expect(html).toContain('新⟦U+200B⟧規則');
    expect(html).toContain('prompt 移除：old_prompt');
    expect(html).toContain('prompt 修改：summary（參數）');
    expect(html).toContain('&quot;topic&quot;');
    expect(html).not.toContain('工具新增');
  });
  it('has nothing to show when everything is the same', () => {
    expect(renderToStaticMarkup(<McpToolChanges result={result({})} onClose={() => {}} />)).toBe('');
  });
});
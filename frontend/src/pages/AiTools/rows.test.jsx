import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import BuiltinToolRow from './BuiltinToolRow';
import { DEFAULT_TOOLS_METADATA } from './builtinTools';
import { describeCustomTool, withBackendDefinitions } from './catalog';
import CustomToolRow from './CustomToolRow';
import McpServerRow from './McpServerRow';
import SkillRow from './SkillRow';
const noop = () => {};
const textOf = (html) => {
  let text = '';
  let inTag = false;
  for (const char of html) {
    if (char === '<') inTag = true;
    else if (char === '>') inTag = false;
    else if (!inTag) text += char;
  }
  return text;
};
const buttonNamed = (html, text) => [...html.matchAll(/<button([^>]*)>(.*?)<\/button>/gs)]
  .map(([, attrs, inner]) => ({ attrs, text: textOf(inner) }))
  .find((button) => button.text.startsWith(text));
const attribute = (attrs, name) => attrs.match(new RegExp(`\\s${name}="([^"]*)"`))?.[1];
const switchInput = (html) => html.match(/<input[^>]*role="switch"[^>]*>/)[0];
describe('built-in tool row', () => {
  const [tool] = withBackendDefinitions(DEFAULT_TOOLS_METADATA, [{
    type: 'function',
    function: {
      name: 'filter_and_count_records',
      parameters: { type: 'object', properties: { date_range: { type: 'string', description: '例如 `2026-08` 或 `2026年8月`' } } },
    },
  }]);
  const html = renderToStaticMarkup(
    <ul>
      <BuiltinToolRow tool={tool} expanded onToggleDetails={noop} onTryExample={noop} />
    </ul>
  );
  it('shows backticked examples in parameter descriptions as code', () => {
    expect(html).toMatch(/例如 <code[^>]*>2026-08<\/code> 或 <code[^>]*>2026年8月<\/code>/);
    expect(textOf(html)).not.toContain('`');
  });
});
describe('custom tool row', () => {
  const tool = describeCustomTool({
    id: 5,
    name: 'send_ticket',
    display_name: '派遣工單',
    description: '發送工單',
    method: 'POST',
    url: 'https://tickets.example.com/dispatch',
    is_enabled: false,
    requires_approval: true,
    credentials_unreadable: true,
  });
  const html = renderToStaticMarkup(
    <ul>
      <CustomToolRow tool={tool} expanded={false} onToggleDetails={noop} onToggle={noop} onTest={noop} onEdit={noop} onDelete={noop} />
    </ul>
  );
  it('labels the row by its heading and names its switch', () => {
    expect(html).toContain('<article aria-labelledby="tool-custom_5">');
    expect(html).toMatch(/<h3[^>]*id="tool-custom_5"[^>]*>派遣工單<\/h3>/);
    const toggle = switchInput(html);
    expect(attribute(toggle, 'aria-label')).toBe('啟用工具「派遣工單」');
    expect(toggle).not.toMatch(/\schecked=""/);
    expect(textOf(html)).toContain('已停用');
  });
  it('shows the approval setting and the credentials notice', () => {
    expect(textOf(html)).toContain('呼叫前需確認');
    expect(textOf(html)).toContain('憑證需要重新輸入');
  });
  it('keeps details collapsed and out of the tab order until expanded', () => {
    const toggle = buttonNamed(html, '詳細資訊');
    expect(attribute(toggle.attrs, 'aria-expanded')).toBe('false');
    const regionId = attribute(toggle.attrs, 'aria-controls');
    const region = html.slice(html.indexOf(`id="${regionId}"`));
    expect(region.slice(0, region.indexOf('>', region.indexOf('<div', 1)) + 1)).toContain('inert=""');
  });
  it('gives repeated actions a unique accessible name', () => {
    expect(buttonNamed(html, '編輯設定').text).toBe('編輯設定「派遣工單」');
    expect(buttonNamed(html, '刪除工具').text).toBe('刪除工具「派遣工單」');
  });
});
describe('MCP server row', () => {
  const server = {
    id: 9,
    name: 'mcp_docs',
    display_name: '文件搜尋',
    transport_type: 'http',
    url: 'https://mcp.example.com/mcp',
    is_enabled: true,
    status: 'error',
    last_error: '連線逾時',
    oauth_authorized: true,
    protocol_version: '2026-07-28',
    discovered_tools: [
      { name: 'search_docs', title: '搜尋文件庫', description: '搜尋文件', annotations: { readOnlyHint: true, openWorldHint: false } },
    ],
  };
  const render = (authorization = null) => renderToStaticMarkup(
    <ul>
      <McpServerRow
        server={server}
        expanded
        discovering={false}
        authorization={authorization}
        onToggleDetails={noop}
        onToggle={noop}
        onDiscover={noop}
        onEdit={noop}
        onStartOAuth={noop}
        onOpenAuthorization={noop}
        onCancelAuthorization={noop}
        onRevokeOAuth={noop}
        onTestTool={noop}
        onDelete={noop}
      />
    </ul>
  );
  const html = render();
  it('shows the connection error and the OAuth actions of an HTTP server', () => {
    expect(textOf(html)).toContain('連線錯誤');
    expect(textOf(html)).toContain('連線逾時');
    expect(buttonNamed(html, '重新 OAuth 授權')).toBeDefined();
    expect(buttonNamed(html, '清除授權')).toBeDefined();
  });
  it('names the authorization server before the authorization page is opened', () => {
    const asked = render({ serverId: 9, issuer: 'https://login.example/\u202Etenant', host: 'auth.example', url: 'https://auth.example/authorize?state=x' });
    expect(asked).toContain('role="alert"');
    expect(asked).toContain('將前往 <bdi dir="ltr">https://login.example/⟦U+202E⟧tenant</bdi> 授權');
    expect(textOf(asked)).toContain('授權頁面在 auth.example');
    expect(buttonNamed(asked, '前往授權')).toBeDefined();
    expect(buttonNamed(asked, '取消')).toBeDefined();
    expect(attribute(buttonNamed(asked, '重新 OAuth 授權').attrs, 'aria-busy')).toBeUndefined();
    expect(buttonNamed(html, '前往授權')).toBeUndefined();
  });
  it('shows that the authorization is being prepared', () => {
    const preparing = render({ serverId: 9 });
    expect(attribute(buttonNamed(preparing, '重新 OAuth 授權').attrs, 'aria-busy')).toBe('true');
    expect(buttonNamed(preparing, '前往授權')).toBeUndefined();
  });
  it('lists the discovered tools with a test action when expanded', () => {
    expect(attribute(buttonNamed(html, '提供的工具（1）').attrs, 'aria-expanded')).toBe('true');
    expect(buttonNamed(html, '線上測試').text).toBe('線上測試 search_docs');
  });
  it('shows the negotiated protocol version and the declared tool hints', () => {
    expect(textOf(html)).toContain('MCP 2026-07-28');
    expect(textOf(html)).toContain('search_docs（搜尋文件庫）');
    expect(textOf(html)).toContain('唯讀');
    expect(textOf(html)).not.toContain('會連到外部');
  });
});
describe('skill row', () => {
  const skill = {
    id: 4,
    name: 'pdf-forms',
    description: '填寫 PDF 表單',
    is_enabled: true,
    files_present: false,
    allowed_user_ids: [1, 2],
    allow_scripts: true,
    warnings: ['缺少 license'],
  };
  const html = renderToStaticMarkup(
    <ul>
      <SkillRow
        skill={skill}
        expanded={false}
        onToggleDetails={noop}
        onToggle={noop}
        onToggleScripts={noop}
        onView={noop}
        onUpload={noop}
        onAccess={noop}
        onUseInChat={noop}
        onDelete={noop}
      />
    </ul>
  );
  it('cannot be used in chat while its files are missing', () => {
    expect(textOf(html)).toContain('找不到技能檔案');
    expect(buttonNamed(html, '在對話中使用').attrs).toMatch(/\sdisabled=""/);
  });
  it('summarises access, scripts and spec warnings on the row', () => {
    expect(textOf(html)).toContain('限 2 位使用者');
    expect(textOf(html)).toContain('可執行腳本');
    expect(textOf(html)).toContain('1 項規格提醒');
  });
  const settingsOf = (changes) => renderToStaticMarkup(
    <ul>
      <SkillRow skill={{ ...skill, ...changes }} expanded onToggleDetails={noop} onToggle={noop} onToggleScripts={noop} onTogglePreapproval={noop} />
    </ul>
  );
  const preapprovalSwitch = (text) => text.match(/<input[^>]*aria-label="允許技能「pdf-forms」列出的工具免核准"[^>]*>/)?.[0];
  it('offers approval-free tools only when the skill lists some', () => {
    expect(preapprovalSwitch(settingsOf({}))).toBeUndefined();
    const off = settingsOf({ allowed_tools: 'send_ticket', preapprove_tools: false });
    expect(preapprovalSwitch(off)).toContain('aria-checked="false"');
    expect(textOf(off)).toContain('列出的工具：send_ticket');
    expect(off.match(/列出的工具免核准/g)).toHaveLength(2);
  });
  it('marks a skill whose tools skip approval', () => {
    const on = settingsOf({ allowed_tools: 'send_ticket', preapprove_tools: true });
    expect(preapprovalSwitch(on)).toContain('aria-checked="true"');
    expect(on.match(/列出的工具免核准/g)).toHaveLength(3);
  });
});
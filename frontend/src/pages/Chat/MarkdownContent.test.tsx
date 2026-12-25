import { afterEach, describe, expect, it, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import MarkdownContent, { nextStep, plainNote, renderTree } from './MarkdownContent';
import { isQuickToParse, parseMarkdown, type MarkdownNode } from './markdownTree';
import remarkCitations from './remarkCitations';
const PLAIN_NOTE = '改以純文字顯示';
const render = (content: string): string => renderToStaticMarkup(<MarkdownContent content={content} />);
const BOLD_LINES = '**品名**：螺絲 **單價**：12 元 **庫存**：300\n'.repeat(400);
const ORDINARY = [
  `| 名稱 | **說明** | 狀態 |\n|---|:-:|--:|\n${'| 項目 *A* | `code` 與 ~~舊值~~ | [連結](https://a.example/x) |\n'.repeat(20)}`,
  `${'- **重點**：_說明_ 與 `a_b_c`，參考[1][2]\n  - 子項 **粗體**\n'.repeat(20)}`,
  `${'這一段有 *強調*、**粗體**、~~刪除~~ 和 snake_case_name。'.repeat(20)}`,
  '> 引用\n>> 第二層\n>>> 第三層\n\n1. 一\n   - 二\n     - 三',
  '```html\n<!-- 註解 -->\n<div>a < b && c > d</div>\n```\n\n行內 `` a`b `` 與 <!-- 註解 --> 之後',
  '結尾標點 https://example.com/path?a=1!!! 與 www.example.org...，還有（https://example.com/a）。',
];
const costly = (length: number): Record<string, string> => ({
  closingBrackets: ']'.repeat(length),
  unclosedBracket: `[${'a '.repeat(length / 2)}`,
  unclosedTitles: '[a](b ('.repeat(length / 7),
  escapedCode: '\\\\``a'.repeat(length / 5),
  bracesAfterWww: `"www.a.example/${'}'.repeat(length)}a`,
  punctuationBeforeEntity: `https://a.example/${'!'.repeat(length / 6)}&${'a'.repeat(length)}`,
  repeatedWww: '_www.a'.repeat(length / 6),
  emphasis: '*a_ '.repeat(length / 4),
  strikethrough: 'a~'.repeat(length / 2),
  punctuationAfterUrl: `https://a.example/${'!'.repeat(length)}a`,
  punctuationAfterWww: `www.a.example/${'?'.repeat(length)}a`,
  brackets: `${'['.repeat(length / 2)}${']'.repeat(length / 2)}`,
  unclosedComments: '<!--a'.repeat(length / 5),
  codeRuns: Array.from({ length: Math.floor(Math.sqrt(length * 2)) }, (_, index) => '`'.repeat(index + 1)).join('a'),
  quotes: `${'>'.repeat(length / 10)}a`,
  tablePadding: `|${'a|'.repeat(length / 8)}\n|${'-|'.repeat(length / 8)}\n${'|a\n'.repeat(length / 6)}`,
});
const NESTED_THEN_BLANK_LINES: Record<string, string> = {
  bullets: '- '.repeat(480),
  numbers: '1. '.repeat(320),
  footnotes: '[^\\]]:'.repeat(160),
  listsAndQuotes: `${'- '.repeat(240)}${'> - '.repeat(120)}`,
  indentedWithTabs: Array.from({ length: 30 }, (_, index) => `${'\t'.repeat(index)}- - a\n`).join(''),
};
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
describe('Markdown parsing limits', () => {
  it.each(ORDINARY)('leaves an ordinary answer unchanged: %#', (markdown) => {
    const sent = structuredClone(parseMarkdown(markdown)) as MarkdownNode;
    const html = renderToStaticMarkup(ReactMarkdown({ children: '', rehypePlugins: [() => () => sent] }));
    const expected = renderToStaticMarkup(<ReactMarkdown remarkPlugins={[remarkGfm, remarkCitations]}>{markdown}</ReactMarkdown>);
    expect(html === expected).toBe(true);
    expect(isQuickToParse(markdown)).toBe(true);
    expect(render(markdown).includes(renderToStaticMarkup(renderTree(sent)))).toBe(true);
  });
  it('formats a long run of bold labels without a blank line', () => {
    expect(isQuickToParse(BOLD_LINES)).toBe(false);
    expect(renderToStaticMarkup(renderTree(parseMarkdown(BOLD_LINES) as MarkdownNode)).split('<strong>')).toHaveLength(1201);
  });
  it.each(Object.keys(costly(60)).filter((name) => name !== 'codeRuns'))('does not parse a long run of %s on the page itself', (name) => {
    const content = costly(24_000)[name];
    expect(isQuickToParse(content)).toBe(false);
    const html = render(content);
    expect(html.includes(PLAIN_NOTE)).toBe(false);
    expect(html.includes(content.slice(0, 20).replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;'))).toBe(true);
  });
  it.each(Object.entries(NESTED_THEN_BLANK_LINES))('does not parse deeply nested %s followed by blank lines on the page itself', (_, nested) => {
    expect(isQuickToParse(`${nested}a${'\n'.repeat(3_840)}b`)).toBe(false);
    expect(isQuickToParse(`${nested}a${'\n   '.repeat(960)}\nb`)).toBe(false);
    expect(isQuickToParse(`${nested.slice(0, 40)}a\n\nb`)).toBe(true);
  });
  it('keeps the same input formatted while it is short', () => {
    for (const [name, content] of Object.entries(costly(240))) {
      expect(isQuickToParse(content), name).toBe(true);
      expect(render(content).includes(PLAIN_NOTE), name).toBe(false);
    }
  });
  it('gives up on results that would be too deep or too large to show', () => {
    const { quotes, tablePadding } = costly(3_000);
    expect(parseMarkdown(quotes)).toBeNull();
    expect(parseMarkdown(costly(24_000).tablePadding)).toBeNull();
    expect(parseMarkdown(tablePadding.slice(0, 100))).not.toBeNull();
    expect(parseMarkdown(`[a]: /${'x'.repeat(20_000)}\n\n${'[a] '.repeat(100)}`)).toBeNull();
    expect(render(quotes).includes(PLAIN_NOTE)).toBe(true);
  });
});
describe('what is shown while a long answer is parsed in the background', () => {
  const tree: MarkdownNode = { type: 'root', children: [] };
  it('starts as plain text and waits for the result', () => {
    expect(nextStep('長文', false, null)).toEqual({ shown: null, parse: true });
  });
  it('is the last result while more text arrives', () => {
    const parsed = { content: '長文', tree };
    expect(nextStep('長文', true, parsed)).toEqual({ shown: parsed, parse: false });
    expect(nextStep('長文加長', true, parsed)).toEqual({ shown: parsed, parse: true });
  });
  it('is the last result while the answer is rewritten, for example with other citation numbers', () => {
    const parsed = { content: '說明[4]', tree };
    expect(nextStep('說明[1]', true, parsed)).toEqual({ shown: parsed, parse: true });
    expect(nextStep('說明[1]', false, parsed)).toEqual({ shown: parsed, parse: true });
    expect(nextStep('說明[1]', false, { content: '說明[4]', tree: null })).toEqual({ shown: null, parse: true });
  });
  it('asks for a reload when the program that formats the text could not be loaded', () => {
    expect(plainNote(null)).toBe('');
    expect(plainNote({ content: '長文', tree: null })).toContain(PLAIN_NOTE);
    expect(plainNote({ content: '長文', tree: null, unavailable: true })).toContain('重新整理頁面');
  });
  it('stays plain after a failure and tries once more when the answer is complete', () => {
    const failed = { content: '長文', tree: null };
    expect(nextStep('長文加長', true, failed)).toEqual({ shown: failed, parse: false });
    expect(nextStep('長文加長', false, failed)).toEqual({ shown: failed, parse: true });
    expect(nextStep('長文', false, failed)).toEqual({ shown: failed, parse: false });
  });
});
describe('external link destination', () => {
  const stubLocation = () => vi.stubGlobal('window', { location: { href: 'http://app.example/', origin: 'http://app.example' } });
  const visible = (html: string): string => html.replace(/<span class="sr-only">.*?<\/span>/g, '').replace(/<[^>]+>/g, '');
  it('shows the host next to a link whose text says something else', () => {
    stubLocation();
    expect(visible(render('[公司入口網站](https://other.example/login)'))).toContain('（other.example）');
    expect(visible(render('[https://trusted.example/a](https://other.example/a)'))).toContain('（other.example）');
    expect(visible(render('https://trusted.example@other.example/a'))).toContain('（other.example）');
    expect(visible(render('![圖表](https://img.example:8443/a.png)'))).toContain('（img.example:8443）');
  });
  it('keeps the host readable next to text that changes the writing direction', () => {
    stubLocation();
    expect(render('[公司政策&#x202E;](https://moc.detsurt.other.example/)')).toMatch(/\u202e.*<bdi dir="ltr"[^>]*>（moc\.detsurt\.other\.example）<\/bdi>/);
  });
  it('keeps the link apart from the writing direction of the text before it', () => {
    stubLocation();
    expect(render('&#x202E;[moc.detsurt.other.example](https://moc.detsurt.other.example/)')).toMatch(/<a [^>]*dir="ltr"/);
    expect(render('&#x202E;![圖表](https://img.example/a.png)')).toMatch(/<a [^>]*dir="ltr"/);
  });
  it('does not repeat the host when the text already is the address', () => {
    stubLocation();
    expect(visible(render('https://docs.example/a?b=1'))).toBe('https://docs.example/a?b=1↗');
    expect(visible(render('www.docs.example'))).toBe('www.docs.example↗');
    expect(visible(render('[首頁](/chat)'))).toBe('首頁');
  });
});
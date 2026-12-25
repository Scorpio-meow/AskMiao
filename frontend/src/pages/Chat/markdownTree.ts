import ReactMarkdown from 'react-markdown';
import remarkCitations from './remarkCitations';
import remarkGfmSafe from './remarkGfmSafe';
const QUICK_WORK_LIMIT = 1_000_000;
const DOCUMENT_WORK_SHARE = 20;
const CONTAINER_WORK = 12;
const TABLE_CELL_ALLOWANCE = 10_000;
const MAX_TREE_DEPTH = 200;
const TREE_SIZE_PER_CHAR = 20;
const TREE_SIZE_ALLOWANCE = 1_000_000;
const PARAGRAPH_BREAK = /\n[ \t]*\r?\n/;
const TOKENS = /[!-/:-@[-`{-~\r\n]|\w{1,16}/g;
const CONTAINER_PREFIX = /^(?:[ >*+-]|\d{1,9}[.)]|\[\^(?:\\.|[^\]\\\s])*\]:)+/gm;
const TABLE_DELIMITER_LINE = /^[ \t>|:-]+$/;
const REMARK_PLUGINS = [remarkGfmSafe, remarkCitations];
export interface MarkdownNode {
  type: string;
  value?: string;
  properties?: Record<string, unknown>;
  children?: MarkdownNode[];
  position?: unknown;
}
const scanWork = (text: string): number => text.length * (text.match(TOKENS)?.length ?? 0);
const containerWork = (text: string): number => {
  let depth = 1;
  for (const [prefix] of text.replaceAll('\t', '    ').matchAll(CONTAINER_PREFIX)) depth = Math.max(depth, prefix.length);
  return depth * (text.match(/\s/g)?.length ?? 0) * CONTAINER_WORK;
};
export const isQuickToParse = (text: string): boolean =>
  text.split(PARAGRAPH_BREAK).reduce((work, paragraph) => work + scanWork(paragraph), scanWork(text) / DOCUMENT_WORK_SHARE + containerWork(text)) <= QUICK_WORK_LIMIT;
const tableCells = (text: string): number => {
  let cells = 0;
  let columns = 0;
  for (const line of text.split(/\r\n?|\n/)) {
    if (!line.trim()) columns = 0;
    else if (line.includes('|') && line.includes('-') && TABLE_DELIMITER_LINE.test(line)) columns = Math.max(columns, line.split('|').length);
    cells += columns;
  }
  return cells;
};
const isTreeBounded = (tree: MarkdownNode, limit: number): boolean => {
  let size = 0;
  let level = [tree];
  for (let depth = 0; level.length > 0; depth++) {
    if (depth > MAX_TREE_DEPTH) return false;
    const next: MarkdownNode[] = [];
    for (const node of level) {
      delete node.position;
      size += 1 + (node.value?.length ?? 0);
      for (const value of Object.values(node.properties ?? {})) size += typeof value === 'string' ? value.length : 1;
      for (const child of node.children ?? []) next.push(child);
    }
    if (size > limit) return false;
    level = next;
  }
  return true;
};
export const parseMarkdown = (text: string): MarkdownNode | null => {
  if (tableCells(text) > text.length + TABLE_CELL_ALLOWANCE) return null;
  let tree: MarkdownNode | null = null;
  const takeTree = () => (root: MarkdownNode) => {
    if (isTreeBounded(root, TREE_SIZE_PER_CHAR * text.length + TREE_SIZE_ALLOWANCE)) tree = root;
    return { type: 'root', children: [] };
  };
  try {
    ReactMarkdown({ children: text, remarkPlugins: REMARK_PLUGINS, rehypePlugins: [takeTree] });
  } catch (error) {
    console.error('Markdown 解析失敗，改以純文字顯示', error);
  }
  return tree;
};
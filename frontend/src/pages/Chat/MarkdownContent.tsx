import React, { createContext, memo, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import ReactMarkdown, { Components } from 'react-markdown';
import { parseInBackground } from './markdownBackground';
import { isQuickToParse, parseMarkdown, type MarkdownNode } from './markdownTree';
import { SourcePopover } from './SourceBadges';
import type { SourceDetail } from './types';
import styles from './MarkdownContent.module.css';
const SOCIAL_PLATFORM_DOMAINS = ['threads.com', 'threads.net', 'instagram.com', 'twitter.com', 'x.com'];
const ACTION_BUTTON_KEYWORDS = ['貼文', '查看', '前往', '開啟', '↗'];
const POST_TIME_PREFIX_REGEX = /^(上午|下午|\d{1,2}:\d{2}|\d{4}[-/年]\d{1,2}[-/月])/;
const POST_AUTHOR_PREFIX_REGEX = /^(?:(\d+)[\.:\s]+)?(@?[\w\.-]+)/;
const POST_LINK_PREFIX_REGEX = /^(連結|來源)[：:]\s*/;
const POST_CONTENT_PREFIX_REGEX = /^(內容)[：:]\s*/;
export const MarkdownResizeContext = createContext<() => void>(() => undefined);
const CitationContext = createContext<SourceDetail[] | undefined>(undefined);
const isSocialUrl = (href?: string): boolean => {
  if (!href) return false;
  try {
    const host = new URL(href).hostname.replace(/^www\./, '');
    return SOCIAL_PLATFORM_DOMAINS.some((domain) => host === domain || host.endsWith(`.${domain}`));
  } catch {
    return false;
  }
};
const parseExternalLink = (href?: string): URL | null => {
  if (!href) return null;
  try {
    const url = new URL(href, window.location.href);
    const isWeb = url.protocol === 'http:' || url.protocol === 'https:';
    return isWeb && url.origin !== window.location.origin ? url : null;
  } catch {
    return null;
  }
};
const showsHost = (text: string, host: string): boolean => {
  const shown = text.trim().toLowerCase().replace(/^https?:\/\//, '');
  return shown === host || (shown.startsWith(host) && '/?#'.includes(shown[host.length]));
};
const ExternalLinkNotice: React.FC<{ host: string; text: string }> = ({ host, text }) => (
  <>
    {!showsHost(text, host) && <bdi dir="ltr" className={styles.linkHost}>（{host}）</bdi>}
    <span className="sr-only">（在新分頁開啟 {host}）</span>
  </>
);
function parsePipeDelimitedPost(children: React.ReactNode): React.ReactNode | null {
  const childArray = React.Children.toArray(children);
  let fullText = '';
  const linkNodes: React.ReactNode[] = [];
  let hasSocialLink = false;
  for (const child of childArray) {
    if (typeof child === 'string') {
      fullText += child;
    } else if (React.isValidElement(child)) {
      const props: any = child.props || {};
      if (child.type === 'code') {
        return null;
      }
      if (child.type === 'a' || props.href) {
        linkNodes.push(child);
        hasSocialLink = hasSocialLink || isSocialUrl(props.href);
        fullText += ' [[LINK]] ';
      } else if (props.children) {
        const textDesc = typeof props.children === 'string' ? props.children : ' ';
        fullText += textDesc;
      }
    }
  }
  if (!hasSocialLink) {
    return null;
  }
  if (!fullText.includes('｜') && !fullText.includes('|')) {
    return null;
  }
  const parts = fullText.split(/[｜|]/).map((p) => p.trim()).filter(Boolean);
  if (parts.length < 2) {
    return null;
  }
  let indexStr = '';
  let authorStr = '';
  let timeStr = '';
  let contentStr = '';
  for (let i = 0; i < parts.length; i++) {
    const p = parts[i];
    if (POST_TIME_PREFIX_REGEX.test(p) && !timeStr) {
      timeStr = p;
      continue;
    }
    const authorMatchPrefix = p.match(POST_AUTHOR_PREFIX_REGEX);
    if (authorMatchPrefix && authorMatchPrefix[0].length === p.length && !authorStr && !p.includes('內容') && !p.includes('連結')) {
      if (authorMatchPrefix[1]) indexStr = authorMatchPrefix[1];
      authorStr = authorMatchPrefix[2].startsWith('@') ? authorMatchPrefix[2] : `@${authorMatchPrefix[2]}`;
      continue;
    }
    if (authorMatchPrefix && !authorStr && !p.includes('內容') && !p.includes('連結') && !p.includes('[[LINK]]')) {
      if (authorMatchPrefix[1]) indexStr = authorMatchPrefix[1];
      authorStr = authorMatchPrefix[2].startsWith('@') ? authorMatchPrefix[2] : `@${authorMatchPrefix[2]}`;
      const rem = p.replace(authorMatchPrefix[0], '').trim();
      if (rem) {
        contentStr += (contentStr ? ' ' : '') + rem;
      }
      continue;
    }
    if (p.includes('[[LINK]]')) {
      const cleaned = p.replace(/\[\[LINK\]\]/g, '').replace(POST_LINK_PREFIX_REGEX, '').trim();
      if (cleaned) {
        contentStr += (contentStr ? ' ' : '') + cleaned;
      }
    } else {
      const cleaned = p.replace(POST_CONTENT_PREFIX_REGEX, '').trim();
      contentStr += (contentStr ? ' ' : '') + cleaned;
    }
  }
  if (!authorStr && !contentStr && linkNodes.length === 0) {
    return null;
  }
  return (
    <div className={styles.socialPostCard}>
      <div className={styles.socialPostHeader}>
        <div className={styles.socialPostAuthorRow}>
          {indexStr && <span className={styles.postIndexBadge}>#{indexStr}</span>}
          {authorStr && <span className={styles.postAuthorBadge}>{authorStr}</span>}
        </div>
        {timeStr && <span className={styles.socialPostTime}>{timeStr}</span>}
      </div>
      {contentStr && <div className={styles.socialPostContent}>{contentStr}</div>}
      {linkNodes.length > 0 && (
        <div className={styles.socialPostFooter}>
          {linkNodes}
        </div>
      )}
    </div>
  );
}
const CitationRef: React.FC<{ citation: number; children: React.ReactNode }> = ({ citation, children }) => {
  const details = useContext(CitationContext);
  const [anchorEl, setAnchorEl] = useState<HTMLElement | null>(null);
  const detail = details?.find((item) => item.citation === citation);
  if (!detail) return <>{children}</>;
  return (
    <>
      <button
        type="button"
        className={styles.citationRef}
        onClick={(event) => setAnchorEl(event.currentTarget)}
        aria-haspopup="dialog"
        aria-expanded={anchorEl !== null}
        aria-label={`來源 ${citation}：${detail.label || detail.source}`}
      >
        {citation}
      </button>
      <SourcePopover detail={detail} anchorEl={anchorEl} onClose={() => setAnchorEl(null)} />
    </>
  );
};
const MARKDOWN_COMPONENTS: Components = {
  sup: ({ node, children, ...props }) => {
    const citation = node?.properties?.dataCitation;
    if (citation === undefined) return <sup {...props}>{children}</sup>;
    return <CitationRef citation={Number(citation)}>{children}</CitationRef>;
  },
  a: ({ node, href, children, ...props }) => {
    const external = parseExternalLink(href);
    const isSocial = isSocialUrl(href);
    const text = String(children);
    const isPill = isSocial || (!external && ACTION_BUTTON_KEYWORDS.some((kw) => text.includes(kw)));
    return (
      <a
        {...props}
        href={href}
        dir="ltr"
        target={external ? '_blank' : undefined}
        rel={external ? 'noopener noreferrer' : undefined}
        className={isPill ? styles.postLinkBadge : styles.markdownLink}
        title={external ? `在新分頁開啟 ${external.href}` : props.title}
      >
        {children}
        {external && !text.includes('↗') && (
          <span className={styles.externalIcon} aria-hidden="true">↗</span>
        )}
        {external && <ExternalLinkNotice host={external.host} text={text} />}
      </a>
    );
  },
  img: ({ node, src, alt }) => {
    const label = `圖片：${alt || src || '（無說明）'}`;
    const external = typeof src === 'string' && /^https?:\/\//i.test(src) ? parseExternalLink(src) : null;
    if (!external) return <span>{label}</span>;
    return (
      <a
        dir="ltr"
        href={src}
        target="_blank"
        rel="noopener noreferrer nofollow"
        referrerPolicy="no-referrer"
        className={styles.markdownLink}
        title={`在新分頁開啟 ${external.href}`}
      >
        {label}
        <span className={styles.externalIcon} aria-hidden="true">↗</span>
        <ExternalLinkNotice host={external.host} text={label} />
      </a>
    );
  },
  table: ({ node, ...props }) => (
    <div className={styles.tableContainer}>
      <table {...props} />
    </div>
  ),
  p: ({ node, children, ...props }) => {
    const card = parsePipeDelimitedPost(children);
    if (card) return card;
    return <p {...props}>{children}</p>;
  },
  li: ({ node, children, ...props }) => {
    const card = parsePipeDelimitedPost(children);
    if (card) return <li className={styles.customListItem} {...props}>{card}</li>;
    return <li {...props}>{children}</li>;
  },
};
const FAILED_NOTE = '這段內容無法以 Markdown 格式顯示，改以純文字顯示。';
const UNAVAILABLE_NOTE = '顯示格式的程式沒有載入，系統可能剛更新過。請重新整理頁面，這段內容目前先以純文字顯示。';
export const PlainAnswer: React.FC<{ content: string; note?: string }> = ({ content, note = FAILED_NOTE }) => (
  <div className={styles.markdownBody}>
    {note && <p className={styles.plainNote}>{note}</p>}
    <div className={styles.plainText}>{content}</div>
  </div>
);
interface ParsedMarkdown {
  content: string;
  tree: MarkdownNode | null;
  unavailable?: boolean;
}
export const plainNote = (parsed: ParsedMarkdown | null): string => {
  if (!parsed) return '';
  return parsed.unavailable ? UNAVAILABLE_NOTE : FAILED_NOTE;
};
export const nextStep = (content: string, streaming: boolean, parsed: ParsedMarkdown | null): { shown: ParsedMarkdown | null; parse: boolean } => {
  const shown = parsed && (parsed.tree !== null || content.startsWith(parsed.content)) ? parsed : null;
  const settled = shown !== null && (shown.content === content || (streaming && shown.tree === null));
  return { shown, parse: !settled };
};
const useParsedMarkdown = (content: string, streaming: boolean): ParsedMarkdown | null => {
  const [parsed, setParsed] = useState<ParsedMarkdown | null>(null);
  const quick = useMemo(() => (isQuickToParse(content) ? { content, tree: parseMarkdown(content) } : null), [content]);
  const cancel = useRef<(() => void) | null>(null);
  const onResize = useContext(MarkdownResizeContext);
  if (quick && parsed?.content !== content) setParsed(quick);
  const { shown, parse } = nextStep(content, streaming, quick ?? parsed);
  useEffect(() => {
    if (!parse || cancel.current) return;
    cancel.current = parseInBackground(content, (tree, unavailable) => {
      cancel.current = null;
      setParsed({ content, tree, unavailable });
    });
  }, [content, parse, parsed]);
  useEffect(() => () => {
    cancel.current?.();
    cancel.current = null;
  }, []);
  const inBackground = quick === null;
  useLayoutEffect(() => {
    if (inBackground && parsed) onResize();
  }, [inBackground, parsed, onResize]);
  return shown;
};
export const renderTree = (tree: MarkdownNode): React.ReactElement =>
  ReactMarkdown({ children: '', rehypePlugins: [() => () => tree], components: MARKDOWN_COMPONENTS });
export const MarkdownContent = memo(function MarkdownContent({ content, citations, streaming = false }: { content: string; citations?: SourceDetail[]; streaming?: boolean }) {
  const parsed = useParsedMarkdown(content, streaming);
  const tree = parsed?.tree;
  const rendered = useMemo(() => tree && renderTree(tree), [tree]);
  if (!rendered) return <PlainAnswer content={content} note={plainNote(parsed)} />;
  return (
    <div className={`${styles.markdownBody} ${streaming ? styles.streaming : ''}`}>
      <CitationContext.Provider value={citations}>
        {rendered}
      </CitationContext.Provider>
    </div>
  );
});
export default MarkdownContent;
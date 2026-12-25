import React, { useEffect, useId, useRef, useState } from 'react';
import type { FilePreview, PreviewBlock, PreviewRun, PreviewSheet, PreviewSlide, PreviewSource } from '../services/api';
import { describeRequestError } from '../utils/secureLogger';
import ErrorBoundary from './ErrorBoundary';
import { createPageQueue, type PageQueue } from './pageQueue';
import { previewFailure, type PreviewFailure } from './previewFailure';
import { Alert, Button, Icon, IconButton, Spinner, Tab, Tabs, Tooltip } from './ui';
import MarkdownContent from '../pages/Chat/MarkdownContent';
import styles from './FilePreviewPanel.module.css';
const PAGE_PRELOAD_MARGIN = '300px 0px';
const PANEL_MIN_WIDTH = 320;
const SPLIT_MAIN_MIN_WIDTH = 360;
const PEEK_PAGE_GAP = 96;
const RESIZE_STEP = 32;
const DESKTOP_PAGE_WIDTH = 1280;
const PAGE_BATCH = 50;
const CONCURRENT_PAGE_LOADS = 2;
const LEVEL_CLASSES = [styles.level0, styles.level1, styles.level2, styles.level3, styles.level4];
const levelClass = (level: number) => LEVEL_CLASSES[Math.min(Math.max(level, 0), LEVEL_CLASSES.length - 1)];
const Loading: React.FC<{ label: string }> = ({ label }) => (
  <div className={styles.loading}>
    <Spinner size={18} color="var(--color-primary)" />
    <span>{label}</span>
  </div>
);
const Runs: React.FC<{ runs: PreviewRun[] }> = ({ runs }) => (
  <>
    {runs.map((run, index) => {
      let node: React.ReactNode = run.text;
      if (run.italic) node = <em>{node}</em>;
      if (run.bold) node = <strong>{node}</strong>;
      return <React.Fragment key={index}>{node}</React.Fragment>;
    })}
  </>
);
const TruncatedNote: React.FC<{ reason: string }> = ({ reason }) => (
  <p className={styles.note}>{reason}，只顯示前面一部分；完整內容請下載檔案。</p>
);
const TableView: React.FC<{ rows: string[][]; truncated: boolean }> = ({ rows, truncated }) => (
  <>
    {rows.length > 0 && (
      <div className={styles.tableWrap}>
        <table className={styles.table}>
          <tbody>
            {rows.map((row, rowIndex) => (
              <tr key={rowIndex}>
                {row.map((cell, cellIndex) => (rowIndex === 0
                  ? <th key={cellIndex} scope="col">{cell}</th>
                  : <td key={cellIndex}>{cell}</td>))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    )}
    {truncated && <TruncatedNote reason="表格很大" />}
  </>
);
const listNumbers = (blocks: PreviewBlock[]): Array<number | null> => {
  const counters: number[] = [];
  return blocks.map((block) => {
    if (block.type !== 'list_item') {
      counters.length = 0;
      return null;
    }
    const level = Math.max(block.level, 0);
    counters.length = level + 1;
    counters[level] = (counters[level] || 0) + 1;
    return block.ordered ? counters[level] : null;
  });
};
const DocumentView: React.FC<{ blocks: PreviewBlock[]; truncated: boolean }> = ({ blocks, truncated }) => {
  const numbers = listNumbers(blocks);
  return (
    <article className={styles.document}>
      {blocks.map((block, index) => {
        if (block.type === 'heading') {
          const Heading = block.level <= 1 ? 'h3' : block.level === 2 ? 'h4' : 'h5';
          return <Heading key={index}><Runs runs={block.runs} /></Heading>;
        }
        if (block.type === 'list_item') {
          return (
            <p key={index} className={`${styles.listItem} ${levelClass(block.level)}`}>
              <span className={styles.marker} aria-hidden="true">{numbers[index] !== null ? `${numbers[index]}.` : '•'}</span>
              <span><Runs runs={block.runs} /></span>
            </p>
          );
        }
        if (block.type === 'table') return <TableView key={index} rows={block.rows} truncated={block.truncated} />;
        return <p key={index}><Runs runs={block.runs} /></p>;
      })}
      {truncated && <TruncatedNote reason="文件很長" />}
    </article>
  );
};
const SheetsView: React.FC<{ sheets: PreviewSheet[]; truncated: boolean }> = ({ sheets, truncated }) => {
  const [active, setActive] = useState(0);
  const sheet = sheets[active];
  return (
    <>
      {truncated && <TruncatedNote reason="工作表很多" />}
      {sheets.length > 1 && (
        <Tabs value={active} onChange={(_, value) => setActive(value)}>
          {sheets.map((item, index) => <Tab key={index} label={item.name} value={index} />)}
        </Tabs>
      )}
      {!sheet || (sheet.rows.length === 0 && !sheet.truncated)
        ? <p className={styles.note}>這張工作表沒有內容。</p>
        : <TableView rows={sheet.rows} truncated={sheet.truncated} />}
    </>
  );
};
const SlidesView: React.FC<{ slides: PreviewSlide[]; truncated: boolean }> = ({ slides, truncated }) => (
  <>
    <ol className={styles.slides}>
      {slides.map((slide) => (
        <li key={slide.number} className={styles.slide}>
          <p className={styles.slideNumber}>第 {slide.number} 頁</p>
          {slide.title && <h3 className={styles.slideTitle}>{slide.title}</h3>}
          {slide.items.map((item, index) => (item.type === 'table'
            ? <TableView key={index} rows={item.rows} truncated={item.truncated} />
            : <p key={index} className={`${styles.listItem} ${levelClass(item.level)}`}><span className={styles.marker} aria-hidden="true">•</span><span>{item.text}</span></p>))}
          {slide.images > 0 && <p className={styles.note}>這一頁有 {slide.images} 張圖片，預覽不顯示圖片。</p>}
          {slide.notes && (
            <div className={styles.notes}>
              <span className={styles.notesLabel}>備忘稿</span>
              <p>{slide.notes}</p>
            </div>
          )}
        </li>
      ))}
    </ol>
    {truncated && <TruncatedNote reason="簡報很長" />}
  </>
);
export const PagePlaceholder: React.FC<{ failure: PreviewFailure | null; onRetry: () => void }> = ({ failure, onRetry }) => (
  <div className={styles.pagePlaceholder}>
    {failure ? (
      <>
        <span>{failure.message}{failure.busy && '。這一頁會自動重試。'}</span>
        <Button size="sm" variant="outline" onClick={onRetry}>重新載入這一頁</Button>
      </>
    ) : <Spinner size={18} color="var(--color-primary)" />}
  </div>
);
const PdfPage: React.FC<{ source: PreviewSource; pageNumber: number; queue: PageQueue }> = ({ source, pageNumber, queue }) => {
  const frame = useRef<HTMLElement>(null);
  const [url, setUrl] = useState<string | null>(null);
  const [failure, setFailure] = useState<PreviewFailure | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const element = frame.current;
    if (!element) return undefined;
    const controller = new AbortController();
    let objectUrl: string | null = null;
    const page = queue({
      load: () => source.page(pageNumber, controller.signal),
      onStart: () => setFailure(null),
      onLoaded: (blob) => {
        observer?.disconnect();
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
      },
      onFailed: setFailure,
    });
    const observer = typeof IntersectionObserver === 'undefined'
      ? null
      : new IntersectionObserver((entries) => page.setVisible(entries[entries.length - 1].isIntersecting), { rootMargin: PAGE_PRELOAD_MARGIN });
    if (observer) observer.observe(element);
    else page.setVisible(true);
    return () => {
      page.stop();
      controller.abort();
      observer?.disconnect();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [source, pageNumber, queue, attempt]);
  const retry = () => {
    setFailure(null);
    setAttempt((value) => value + 1);
  };
  return (
    <figure ref={frame} className={styles.page}>
      {url
        ? <img src={url} alt={`第 ${pageNumber} 頁`} className={styles.pageImage} />
        : <PagePlaceholder failure={failure} onRetry={retry} />}
      <figcaption className={styles.pageNumber}>第 {pageNumber} 頁</figcaption>
    </figure>
  );
};
const PagesView: React.FC<{ source: PreviewSource; pageCount: number }> = ({ source, pageCount }) => {
  const [limit, setLimit] = useState(PAGE_BATCH);
  const [queue] = useState(() => createPageQueue(CONCURRENT_PAGE_LOADS));
  const shown = Math.min(limit, pageCount);
  return (
    <div className={styles.pages}>
      {Array.from({ length: shown }, (_, index) => <PdfPage key={index} source={source} pageNumber={index + 1} queue={queue} />)}
      {shown < pageCount && (
        <Button size="sm" variant="outline" onClick={() => setLimit(shown + PAGE_BATCH)}>
          顯示更多頁（已顯示 {shown}，共 {pageCount}）
        </Button>
      )}
    </div>
  );
};
type HtmlPreviewData = Extract<FilePreview, { type: 'html' }>;
const SCRIPT_PATTERN = /<script|\son\w+\s*=|javascript:/i;
const SHOWN_HOSTS = 3;
const hostList = (hosts: string[]) => hosts.slice(0, SHOWN_HOSTS).join('、') + (hosts.length > SHOWN_HOSTS ? ' 等網站' : ' ');
export const desktopFrame = (width: number, height: number): React.CSSProperties | undefined => {
  if (width <= 0 || width >= DESKTOP_PAGE_WIDTH) return undefined;
  const scale = width / DESKTOP_PAGE_WIDTH;
  return { width: `${DESKTOP_PAGE_WIDTH}px`, height: `${height / scale}px`, transform: `scale(${scale})` };
};
const HtmlView: React.FC<{ preview: HtmlPreviewData; source: PreviewSource }> = ({ preview, source }) => {
  const area = useRef<HTMLDivElement>(null);
  const [mode, setMode] = useState<'page' | 'source'>('page');
  const [desktop, setDesktop] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [link, setLink] = useState<{ attempt: number; url: string } | null>(null);
  const [failedAttempt, setFailedAttempt] = useState<number | null>(null);
  const [loads, setLoads] = useState(0);
  const [size, setSize] = useState<{ width: number; height: number } | null>(null);
  const [runScripts, setRunScripts] = useState(false);
  const hasScripts = preview.truncated || SCRIPT_PATTERN.test(preview.text);
  const url = link?.attempt === attempt ? link.url : null;
  const failed = failedAttempt === attempt;
  useEffect(() => {
    let active = true;
    if (!source.viewUrl) return undefined;
    source.viewUrl(runScripts)
      .then((value) => {
        if (active) setLink({ attempt, url: value });
      })
      .catch((err) => {
        console.warn('開啟網頁預覽失敗', describeRequestError(err));
        if (active) setFailedAttempt(attempt);
      });
    return () => {
      active = false;
    };
  }, [source, attempt, runScripts]);
  useEffect(() => {
    const element = area.current;
    if (!element || typeof ResizeObserver === 'undefined') return undefined;
    const observer = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width > 0) setSize({ width: entry.contentRect.width, height: entry.contentRect.height });
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  const reload = () => {
    setLoads(0);
    setAttempt((value) => value + 1);
  };
  const allowScripts = () => {
    setRunScripts(true);
    reload();
  };
  const frameStyle = desktop && size ? desktopFrame(size.width, size.height) : undefined;
  return (
    <div className={styles.htmlView}>
      <div className={styles.frameBar}>
        <Tabs value={mode} onChange={(_, value) => setMode(value)} className={styles.frameTabs}>
          <Tab label="預覽" value="page" />
          <Tab label="原始碼" value="source" />
        </Tabs>
        {mode === 'page' && (
          <div className={styles.frameActions}>
            <Tooltip title={desktop ? '改回符合面板寬度' : '用電腦版面顯示，縮小到面板寬度'}>
              <IconButton size="sm" className={desktop ? styles.toggleOn : ''} onClick={() => setDesktop((value) => !value)} aria-label="電腦版面" aria-pressed={desktop}>
                <Icon name="monitor" size={16} />
              </IconButton>
            </Tooltip>
            <Tooltip title="重新載入">
              <IconButton size="sm" onClick={reload} aria-label="重新載入網頁">
                <Icon name="refresh" size={16} />
              </IconButton>
            </Tooltip>
          </div>
        )}
      </div>
      {mode === 'page' && hasScripts && !runScripts && (
        <div className={styles.frameNotice} role="note">
          <span>沒有執行網頁裡的腳本，所以按鈕和圖表可能沒有反應。腳本能把網頁內容傳到外部，信任這個網頁再執行。</span>
          <Button size="sm" variant="outline" onClick={allowScripts}>執行腳本</Button>
        </div>
      )}
      {mode === 'page' && preview.outside_hosts.length > 0 && (
        <div className={styles.frameNotice} role="note">
          <span>這個網頁要從 {hostList(preview.outside_hosts)}載入樣式、圖片、程式或資料。預覽不會載入其他網站的內容，所以畫面可能不完整；信任這個網頁的話，請下載後用瀏覽器開啟。</span>
        </div>
      )}
      {mode === 'page' && loads > 1 && (
        <div className={styles.frameNotice} role="status">
          <span>網頁換頁了。預覽只能顯示這一個檔案，連到其他頁面或網站的連結打不開。</span>
          <Button size="sm" variant="outline" onClick={reload}>回到網頁</Button>
        </div>
      )}
      <div ref={area} className={styles.frameArea} hidden={mode !== 'page'}>
        {(failed || !source.viewUrl) && <div className={styles.frameStatus}><Alert severity="error">無法開啟網頁預覽，請按重新載入再試一次</Alert></div>}
        {!failed && source.viewUrl && loads === 0 && <div className={styles.frameStatus}><Loading label="載入網頁…" /></div>}
        {url && (
          <iframe
            className={`${styles.frame} ${frameStyle ? styles.frameScaled : ''}`}
            style={frameStyle}
            src={url}
            sandbox={runScripts ? 'allow-scripts' : ''}
            referrerPolicy="no-referrer"
            title={`${source.filename} 的網頁預覽`}
            onLoad={() => setLoads((value) => value + 1)}
          />
        )}
      </div>
      {mode === 'source' && (
        <div className={styles.sourceArea}>
          <pre className={styles.text}>{preview.text}</pre>
          {preview.truncated && <TruncatedNote reason="內容很長" />}
        </div>
      )}
    </div>
  );
};
export const PreviewContent: React.FC<{ preview: FilePreview; source: PreviewSource }> = ({ preview, source }) => {
  switch (preview.type) {
    case 'pages':
      return <PagesView source={source} pageCount={preview.page_count} />;
    case 'document':
      return <DocumentView blocks={preview.blocks} truncated={preview.truncated} />;
    case 'sheets':
      return <SheetsView sheets={preview.sheets} truncated={preview.truncated} />;
    case 'slides':
      return <SlidesView slides={preview.slides} truncated={preview.truncated} />;
    case 'html':
      return <HtmlView preview={preview} source={source} />;
    case 'unsupported':
      return <Alert severity="info">{preview.reason}</Alert>;
    default:
      return (
        <>
          {preview.notice && <Alert severity="info">{preview.notice}</Alert>}
          {preview.type === 'markdown' ? <MarkdownContent content={preview.text} /> : <pre className={styles.text}>{preview.text}</pre>}
          {preview.truncated && <TruncatedNote reason="內容很長" />}
        </>
      );
  }
};
export const PreviewLoadFailure: React.FC<{ failure: PreviewFailure; onRetry: () => void }> = ({ failure, onRetry }) => (
  <Alert severity={failure.busy ? 'warning' : 'error'} action={<Button size="sm" variant="outline" onClick={onRetry}>重試</Button>}>
    {failure.message}
  </Alert>
);
interface FilePreviewPanelProps {
  source: PreviewSource;
  placement: 'split' | 'peek';
  onClose: () => void;
  onDownload?: () => void;
}
export const FilePreviewPanel: React.FC<FilePreviewPanelProps> = ({ source, placement, onClose, onDownload }) => {
  const titleId = useId();
  const panel = useRef<HTMLElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const drag = useRef<{ startX: number; startWidth: number } | null>(null);
  const [width, setWidth] = useState<number | null>(null);
  const [dragging, setDragging] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [preview, setPreview] = useState<FilePreview | null>(null);
  const [failure, setFailure] = useState<PreviewFailure | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    source.load()
      .then((value) => {
        if (active) setPreview(value);
      })
      .catch(async (err) => {
        console.warn('載入檔案預覽失敗', describeRequestError(err));
        const failed = await previewFailure(err, '無法預覽這個檔案，可能已被刪除；請稍後再試或直接下載');
        if (active) setFailure(failed);
      });
    return () => {
      active = false;
    };
  }, [source, attempt]);
  const retry = () => {
    setFailure(null);
    setAttempt((value) => value + 1);
    title.current?.focus();
  };
  const [opener] = useState(() => (document.activeElement instanceof HTMLElement ? document.activeElement : null));
  useEffect(() => {
    title.current?.focus();
    return () => {
      if (opener?.isConnected && (!document.activeElement || document.activeElement === document.body)) opener.focus();
    };
  }, [opener]);
  const currentWidth = () => panel.current?.getBoundingClientRect().width ?? PANEL_MIN_WIDTH;
  const clampWidth = (value: number) => {
    const element = panel.current;
    const neighbor = element?.previousElementSibling;
    const available = placement === 'split' && element && neighbor
      ? element.getBoundingClientRect().width + neighbor.getBoundingClientRect().width - SPLIT_MAIN_MIN_WIDTH
      : window.innerWidth - PEEK_PAGE_GAP;
    return Math.round(Math.min(Math.max(value, PANEL_MIN_WIDTH), Math.max(available, PANEL_MIN_WIDTH)));
  };
  const stopDragging = () => {
    drag.current = null;
    setDragging(false);
  };
  const handlePointerDown = (event: React.PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = { startX: event.clientX, startWidth: currentWidth() };
    setDragging(true);
  };
  const handlePointerMove = (event: React.PointerEvent<HTMLDivElement>) => {
    if (drag.current) setWidth(clampWidth(drag.current.startWidth + drag.current.startX - event.clientX));
  };
  const handleSeparatorKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Escape' && drag.current) {
      event.stopPropagation();
      setWidth(Math.round(drag.current.startWidth));
      stopDragging();
    } else if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      event.preventDefault();
      setWidth(clampWidth(currentWidth() + (event.key === 'ArrowLeft' ? RESIZE_STEP : -RESIZE_STEP)));
    }
  };
  const handlePanelKeyDown = (event: React.KeyboardEvent<HTMLElement>) => {
    if (event.key === 'Escape' && !drag.current) {
      event.stopPropagation();
      onClose();
    }
  };
  const className = [
    styles.panel,
    placement === 'split' ? styles.split : styles.peek,
    expanded ? styles.expanded : '',
    dragging ? styles.dragging : '',
  ].filter(Boolean).join(' ');
  return (
    <aside
      ref={panel}
      className={className}
      aria-labelledby={titleId}
      onKeyDown={handlePanelKeyDown}
      style={width === null ? undefined : ({ '--preview-width': `${width}px` } as React.CSSProperties)}
    >
      {!expanded && (
        <div
          role="separator"
          aria-orientation="vertical"
          aria-label="調整預覽寬度"
          aria-valuemin={PANEL_MIN_WIDTH}
          aria-valuenow={width ?? undefined}
          tabIndex={0}
          className={styles.separator}
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={stopDragging}
          onPointerCancel={stopDragging}
          onLostPointerCapture={stopDragging}
          onKeyDown={handleSeparatorKeyDown}
        />
      )}
      <header className={styles.header}>
        <h2 id={titleId} ref={title} tabIndex={-1} className={styles.title} title={source.filename}>{source.filename}</h2>
        {onDownload && (
          <Tooltip title="下載">
            <IconButton size="sm" onClick={onDownload} aria-label="下載">
              <Icon name="download" size={16} />
            </IconButton>
          </Tooltip>
        )}
        <Tooltip title={expanded ? '還原' : '放大'}>
          <IconButton size="sm" className={styles.expandToggle} onClick={() => setExpanded((value) => !value)} aria-label={expanded ? '還原預覽大小' : '放大預覽'} aria-pressed={expanded}>
            <Icon name={expanded ? 'minimize' : 'maximize'} size={16} />
          </IconButton>
        </Tooltip>
        <Tooltip title="關閉">
          <IconButton size="sm" onClick={onClose} aria-label="關閉預覽">
            <Icon name="close" size={16} />
          </IconButton>
        </Tooltip>
      </header>
      <div className={preview?.type === 'html' ? `${styles.body} ${styles.bodyFlush}` : styles.body}>
        {failure && <PreviewLoadFailure failure={failure} onRetry={retry} />}
        {!failure && !preview && <Loading label="載入預覽…" />}
        {preview && (
          <ErrorBoundary fallback={<Alert severity="error">無法顯示這個檔案的預覽，請直接下載檔案。</Alert>}>
            <PreviewContent preview={preview} source={source} />
          </ErrorBoundary>
        )}
      </div>
    </aside>
  );
};
export default FilePreviewPanel;
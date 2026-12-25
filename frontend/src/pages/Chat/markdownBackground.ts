import type { MarkdownNode } from './markdownTree';
export const PARSE_TIMEOUT_MS = 10_000;
interface Job {
  text: string;
  onParsed: (tree: MarkdownNode | null, unavailable: boolean) => void;
}
const jobs: Job[] = [];
let worker: Worker | null = null;
let ready = false;
let timer: ReturnType<typeof setTimeout> | undefined;
const stopWorker = () => {
  worker?.terminate();
  worker = null;
  ready = false;
};
const finish = (tree: MarkdownNode | null, unavailable = false) => {
  clearTimeout(timer);
  jobs.shift()?.onParsed(tree, unavailable);
  startNext();
};
const abandon = (reason: unknown) => {
  console.error('Markdown 解析沒有完成，改以純文字顯示', reason);
  const loaded = ready;
  stopWorker();
  finish(null, !loaded);
};
const send = () => {
  worker?.postMessage(jobs[0].text);
  timer = setTimeout(() => abandon('超過時間上限'), PARSE_TIMEOUT_MS);
};
const startWorker = () => {
  worker = new Worker(new URL('./markdownWorker.ts', import.meta.url), { type: 'module' });
  worker.onerror = (event) => abandon(event.message);
  worker.onmessage = ({ data }: MessageEvent<MarkdownNode | null | 'ready'>) => {
    if (data !== 'ready') {
      finish(data);
      return;
    }
    ready = true;
    if (jobs.length > 0) send();
  };
};
function startNext() {
  if (jobs.length === 0) return;
  if (ready) send();
  else if (!worker) startWorker();
}
export const parseInBackground = (text: string, onParsed: Job['onParsed']): (() => void) => {
  const job = { text, onParsed };
  jobs.splice(1, 0, job);
  if (jobs.length === 1) startNext();
  return () => {
    job.onParsed = () => undefined;
    const position = jobs.indexOf(job);
    if (position > 0) jobs.splice(position, 1);
  };
};
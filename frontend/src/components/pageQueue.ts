import { describeRequestError } from '../utils/secureLogger';
import { previewFailure, type PreviewFailure } from './previewFailure';
export const PAGE_LOAD_DELAY_MS = 300;
export const BUSY_RETRY_DELAY_MS = 5_000;
interface QueuedPage {
  load: () => Promise<Blob>;
  onStart: () => void;
  onLoaded: (page: Blob) => void;
  onFailed: (failure: PreviewFailure) => void;
}
export const createPageQueue = (limit: number) => {
  const waiting: (() => void)[] = [];
  let running = 0;
  const startNext = () => {
    while (running < limit && waiting.length > 0) {
      running += 1;
      waiting.shift()?.();
    }
  };
  return ({ load, onStart, onLoaded, onFailed }: QueuedPage) => {
    let visible = false;
    let loading = false;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const start = async () => {
      loading = true;
      onStart();
      try {
        const page = await load();
        if (stopped) return;
        stopped = true;
        onLoaded(page);
      } catch (err) {
        if (stopped) return;
        console.warn('載入預覽頁面失敗', describeRequestError(err));
        const failure = await previewFailure(err, '這一頁暫時無法顯示');
        loading = false;
        if (stopped) return;
        onFailed(failure);
        if (failure.busy && visible) timer = setTimeout(enqueue, BUSY_RETRY_DELAY_MS);
      } finally {
        running -= 1;
        startNext();
      }
    };
    const enqueue = () => {
      waiting.push(start);
      startNext();
    };
    const leave = () => {
      visible = false;
      clearTimeout(timer);
      const position = waiting.indexOf(start);
      if (position >= 0) waiting.splice(position, 1);
    };
    return {
      setVisible: (next: boolean) => {
        if (next === visible) return;
        leave();
        visible = next;
        if (visible && !loading && !stopped) timer = setTimeout(enqueue, PAGE_LOAD_DELAY_MS);
      },
      stop: () => {
        stopped = true;
        leave();
      },
    };
  };
};
export type PageQueue = ReturnType<typeof createPageQueue>;
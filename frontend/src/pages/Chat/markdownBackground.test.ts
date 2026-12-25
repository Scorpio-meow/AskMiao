import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { MarkdownNode } from './markdownTree';
class FakeWorker {
  static started: FakeWorker[] = [];
  onmessage?: (event: { data: unknown }) => void;
  onerror?: (event: { message: string }) => void;
  received: string[] = [];
  terminated = false;
  constructor() {
    FakeWorker.started.push(this);
  }
  postMessage(text: string) {
    this.received.push(text);
  }
  terminate() {
    this.terminated = true;
  }
}
const tree = (value: string): MarkdownNode => ({ type: 'root', children: [{ type: 'text', value }] });
let parseInBackground: typeof import('./markdownBackground').parseInBackground;
let timeout: number;
const latest = () => FakeWorker.started[FakeWorker.started.length - 1];
beforeEach(async () => {
  FakeWorker.started = [];
  vi.useFakeTimers();
  vi.stubGlobal('Worker', FakeWorker);
  vi.spyOn(console, 'error').mockImplementation(() => undefined);
  vi.resetModules();
  ({ parseInBackground, PARSE_TIMEOUT_MS: timeout } = await import('./markdownBackground'));
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
describe('background Markdown parsing', () => {
  it('sends one text at a time to a single worker once it is ready', () => {
    const results: unknown[] = [];
    parseInBackground('一', (result) => results.push(result));
    parseInBackground('二', (result) => results.push(result));
    expect(latest().received).toEqual([]);
    latest().onmessage?.({ data: 'ready' });
    expect(latest().received).toEqual(['一']);
    latest().onmessage?.({ data: tree('一') });
    expect(latest().received).toEqual(['一', '二']);
    latest().onmessage?.({ data: null });
    expect(results).toEqual([tree('一'), null]);
    parseInBackground('三', () => undefined);
    expect(latest().received).toEqual(['一', '二', '三']);
    expect(FakeWorker.started).toHaveLength(1);
  });
  it('takes the newest waiting text first, which is the one on screen', () => {
    for (const text of ['一', '二', '三']) parseInBackground(text, () => undefined);
    latest().onmessage?.({ data: 'ready' });
    latest().onmessage?.({ data: null });
    latest().onmessage?.({ data: null });
    expect(latest().received).toEqual(['一', '三', '二']);
  });
  it('stops a text that takes too long and goes on with the next one in a new worker', () => {
    const results: unknown[] = [];
    parseInBackground('慢', (result) => results.push(result));
    parseInBackground('快', (result) => results.push(result));
    const slow = latest();
    slow.onmessage?.({ data: 'ready' });
    vi.advanceTimersByTime(timeout);
    expect(slow.terminated).toBe(true);
    expect(results).toEqual([null]);
    expect(FakeWorker.started).toHaveLength(2);
    latest().onmessage?.({ data: 'ready' });
    latest().onmessage?.({ data: tree('快') });
    expect(results).toEqual([null, tree('快')]);
    vi.advanceTimersByTime(timeout);
    expect(latest().terminated).toBe(false);
  });
  it('does not count the time the worker itself needs to load', () => {
    const onParsed = vi.fn();
    parseInBackground('一', onParsed);
    vi.advanceTimersByTime(timeout * 2);
    expect(onParsed).not.toHaveBeenCalled();
    latest().onerror?.({ message: '載入失敗' });
    expect(onParsed).toHaveBeenCalledWith(null, true);
  });
  it('tells a program that could not be loaded from a text that could not be parsed', () => {
    const onParsed = vi.fn();
    parseInBackground('一', onParsed);
    latest().onmessage?.({ data: 'ready' });
    latest().onerror?.({ message: '記憶體不足' });
    expect(onParsed).toHaveBeenCalledWith(null, false);
  });
  it('drops a waiting text that is no longer shown', () => {
    const cancelled = vi.fn();
    parseInBackground('一', () => undefined);
    const cancelRunning = parseInBackground('二', cancelled);
    cancelRunning();
    parseInBackground('三', () => undefined);
    latest().onmessage?.({ data: 'ready' });
    latest().onmessage?.({ data: null });
    expect(latest().received).toEqual(['一', '三']);
    expect(cancelled).not.toHaveBeenCalled();
  });
  it('ignores the result of a running text that is no longer shown', () => {
    const cancelled = vi.fn();
    const cancel = parseInBackground('一', cancelled);
    latest().onmessage?.({ data: 'ready' });
    cancel();
    latest().onmessage?.({ data: tree('一') });
    expect(cancelled).not.toHaveBeenCalled();
  });
});
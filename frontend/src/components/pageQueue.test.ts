import { AxiosError, type InternalAxiosRequestConfig } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { BUSY_RETRY_DELAY_MS, PAGE_LOAD_DELAY_MS, createPageQueue } from './pageQueue';
const failure = (status: number) => {
  const config = { headers: {} } as InternalAxiosRequestConfig;
  return new AxiosError('失敗', undefined, config, null, { data: { detail: '請稍後' }, status, statusText: '', headers: {}, config });
};
const openPages = (count: number) => {
  const queue = createPageQueue(2);
  const requests: { page: number; answer: (blob: Blob) => void; fail: (error: unknown) => void }[] = [];
  const pages = Array.from({ length: count }, (_, page) => {
    const events: string[] = [];
    const handle = queue({
      load: () => new Promise((answer, fail) => {
        requests.push({ page, answer, fail });
      }),
      onStart: () => events.push('start'),
      onLoaded: () => events.push('loaded'),
      onFailed: ({ busy, message }) => events.push(`${busy ? 'busy' : 'failed'}:${message}`),
    });
    return { ...handle, events };
  });
  return { pages, requests, requested: () => requests.map(({ page }) => page) };
};
beforeEach(() => {
  vi.useFakeTimers();
  vi.spyOn(console, 'warn').mockImplementation(() => undefined);
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});
describe('pages of a preview', () => {
  it('load two at a time', async () => {
    const { pages, requests, requested } = openPages(5);
    pages.forEach((page) => page.setVisible(true));
    await vi.advanceTimersByTimeAsync(PAGE_LOAD_DELAY_MS);
    expect(requested()).toEqual([0, 1]);
    requests[0].answer(new Blob());
    await vi.advanceTimersByTimeAsync(0);
    expect(requested()).toEqual([0, 1, 2]);
    requests[1].fail(failure(500));
    await vi.advanceTimersByTimeAsync(0);
    expect(requested()).toEqual([0, 1, 2, 3]);
    expect(pages[0].events).toEqual(['start', 'loaded']);
    expect(pages[1].events).toEqual(['start', 'failed:這一頁暫時無法顯示']);
  });
  it('are dropped from the queue when they leave the screen before their turn', async () => {
    const { pages, requests, requested } = openPages(4);
    pages.forEach((page) => page.setVisible(true));
    await vi.advanceTimersByTimeAsync(PAGE_LOAD_DELAY_MS);
    pages[2].setVisible(false);
    requests[0].answer(new Blob());
    requests[1].answer(new Blob());
    await vi.advanceTimersByTimeAsync(0);
    expect(requested()).toEqual([0, 1, 3]);
    pages[2].setVisible(true);
    await vi.advanceTimersByTimeAsync(PAGE_LOAD_DELAY_MS);
    expect(requested()).toEqual([0, 1, 3, 2]);
  });
  it('are not requested when they only pass by', async () => {
    const { pages, requested } = openPages(1);
    pages[0].setVisible(true);
    await vi.advanceTimersByTimeAsync(PAGE_LOAD_DELAY_MS - 1);
    pages[0].setVisible(false);
    await vi.advanceTimersByTimeAsync(PAGE_LOAD_DELAY_MS);
    expect(requested()).toEqual([]);
  });
  it('try again on their own while the server is busy and they stay on screen', async () => {
    const { pages, requests, requested } = openPages(1);
    pages[0].setVisible(true);
    await vi.advanceTimersByTimeAsync(PAGE_LOAD_DELAY_MS);
    requests[0].fail(failure(429));
    await vi.advanceTimersByTimeAsync(BUSY_RETRY_DELAY_MS);
    expect(requested()).toEqual([0, 0]);
    expect(pages[0].events).toEqual(['start', 'busy:請稍後', 'start']);
    requests[1].fail(failure(429));
    await vi.advanceTimersByTimeAsync(0);
    pages[0].setVisible(false);
    await vi.advanceTimersByTimeAsync(BUSY_RETRY_DELAY_MS);
    expect(requested()).toEqual([0, 0]);
  });
  it('do not repeat a request that failed for another reason', async () => {
    const { pages, requests, requested } = openPages(1);
    pages[0].setVisible(true);
    await vi.advanceTimersByTimeAsync(PAGE_LOAD_DELAY_MS);
    requests[0].fail(failure(500));
    await vi.advanceTimersByTimeAsync(BUSY_RETRY_DELAY_MS * 2);
    expect(requested()).toEqual([0]);
  });
  it('give their place to the others when the preview closes them', async () => {
    const { pages, requests, requested } = openPages(3);
    pages.forEach((page) => page.setVisible(true));
    await vi.advanceTimersByTimeAsync(PAGE_LOAD_DELAY_MS);
    pages[0].stop();
    requests[0].fail(new Error('canceled'));
    await vi.advanceTimersByTimeAsync(0);
    expect(requested()).toEqual([0, 1, 2]);
    expect(pages[0].events).toEqual(['start']);
  });
});
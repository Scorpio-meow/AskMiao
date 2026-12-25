import { AxiosError, type InternalAxiosRequestConfig } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import api, { chatService, documentService } from '../services/api';
import { previewFailure } from './previewFailure';
const BUSY = '目前處理檔案的人較多，請稍後再試';
const FALLBACK = '無法顯示';
const answerWith = (status: number, body: string) => {
  api.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
    const data = config.responseType === 'blob' ? new Blob([body], { type: 'application/json' }) : JSON.parse(body);
    throw new AxiosError('失敗', undefined, config, null, { data, status, statusText: '', headers: {}, config });
  };
};
const failureOf = (request: Promise<unknown>) => request.then(() => { throw new Error('應該失敗'); }, (error) => previewFailure(error, FALLBACK));
const file = { id: 3, filename: '報告.pdf' };
const sources = [chatService.conversationFilePreview(file), documentService.documentPreview(file)];
beforeEach(() => {
  vi.stubGlobal('localStorage', { getItem: () => null, setItem: () => undefined, removeItem: () => undefined });
  vi.spyOn(console, 'warn').mockImplementation(() => undefined);
});
afterEach(() => {
  delete api.defaults.adapter;
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
describe('preview failures', () => {
  it('passes on what the server says when it is busy, for the preview and for a single page', async () => {
    answerWith(429, JSON.stringify({ detail: BUSY }));
    for (const source of sources) {
      expect(await failureOf(source.load())).toEqual({ busy: true, message: BUSY });
      expect(await failureOf(source.page(2, new AbortController().signal))).toEqual({ busy: true, message: BUSY });
    }
  });
  it('uses the general message for other failures and unreadable answers', async () => {
    const general = { busy: false, message: FALLBACK };
    answerWith(404, JSON.stringify({ detail: '找不到這一頁' }));
    expect(await failureOf(sources[0].page(2, new AbortController().signal))).toEqual(general);
    answerWith(429, 'null');
    expect(await failureOf(sources[0].load())).toEqual(general);
    expect(await failureOf(sources[0].page(2, new AbortController().signal))).toEqual(general);
    expect(await previewFailure(new Error('斷線'), FALLBACK)).toEqual(general);
  });
});
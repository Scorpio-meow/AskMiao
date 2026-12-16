import { afterEach, describe, expect, it, vi } from 'vitest';
import { readAttachment } from './ChatInputArea';
class DataUrlReader {
  result: string | null = null;
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  readAsDataURL(file: File) {
    this.result = `data:${file.type};base64,`;
    this.onload?.();
  }
}
describe('readAttachment', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });
  it('reads files on a plain HTTP page where crypto.randomUUID does not exist', async () => {
    vi.stubGlobal('FileReader', DataUrlReader);
    vi.stubGlobal('crypto', {});
    const files = [new File(['a'], 'a.png', { type: 'image/png' }), new File(['b'], 'b.pdf', { type: 'application/pdf' })];
    const attachments = await Promise.all(files.map(readAttachment));
    expect(attachments.map((attachment) => attachment?.filename)).toEqual(['a.png', 'b.pdf']);
    expect(new Set(attachments.map((attachment) => attachment?.id)).size).toBe(2);
  });
});
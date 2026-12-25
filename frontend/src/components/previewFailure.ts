import { isAxiosError } from 'axios';
const HTTP_TOO_MANY_REQUESTS = 429;
export interface PreviewFailure {
  busy: boolean;
  message: string;
}
export const previewFailure = async (error: unknown, fallback: string): Promise<PreviewFailure> => {
  if (isAxiosError(error) && error.response?.status === HTTP_TOO_MANY_REQUESTS) {
    try {
      const { data } = error.response;
      const { detail } = data instanceof Blob ? JSON.parse(await data.text()) : data;
      if (typeof detail === 'string' && detail) return { busy: true, message: detail };
    } catch (err) {
      console.warn('無法讀取伺服器的說明', err);
    }
  }
  return { busy: false, message: fallback };
};
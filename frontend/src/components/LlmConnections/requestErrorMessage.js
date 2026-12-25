import { AccessChangedError } from '../../services/accessUpdates';
const FIELD_MESSAGES = {
  email: '請輸入有效的電子郵件地址',
  username: '使用者名稱需為 3–50 個字元，只能包含中文、英文字母、數字、底線（_）與連字號（-）',
};
const itemMessage = ({ loc, msg }) => FIELD_MESSAGES[loc?.at(-1)] || (msg || '').replace(/^Value error, /, '');
export const requestErrorMessage = (err, fallback) => {
  if (err instanceof AccessChangedError) return err.message;
  const detail = err?.response?.data?.detail;
  if (typeof detail === 'string' && detail) return detail;
  if (Array.isArray(detail)) return detail.map(itemMessage).filter(Boolean).join('；') || fallback;
  return fallback;
};
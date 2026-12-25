import styles from './AiTools.module.css';
export const SECRET_FIELD_HINT = '已儲存的金鑰以 •••••••• 顯示，保持不變即沿用原值；要更換時請輸入完整的新值';
export const CREDENTIALS_UNREADABLE_NOTICE = '已儲存的憑證無法以目前的 TOOL_SECRETS_KEY 解密（金鑰可能已更換），憑證欄位因此顯示為空白。重新輸入憑證並儲存之前，這個工具無法執行。編輯後儲存時，留空的憑證會被清除；如果只是金鑰設定錯誤，請先改回原本的金鑰。';
export const getRequestErrorMessage = (err, fallback) => {
  const detail = err?.response?.data?.detail;
  if (typeof detail === 'string' && detail) return detail;
  if (err instanceof Error && err.message && !err.response) return err.message;
  return fallback;
};
export const describeResult = (message, name) => {
  const end = message.search(/[；。](?=[^])/);
  const summary = end < 0 ? message : message.slice(0, end);
  return { title: name ? `「${name}」${summary}` : summary, followUp: end < 0 ? '' : message.slice(end + 1) };
};
export const openInNewTab = (url) => {
  const tab = window.open('', '_blank');
  if (!tab) {
    window.location.assign(url);
    return;
  }
  tab.opener = null;
  tab.location.href = url;
};
export const getMethodClass = (method) => {
  switch (method?.toUpperCase()) {
    case 'GET': return styles.methodGet;
    case 'POST': return styles.methodPost;
    case 'PUT': return styles.methodPut;
    case 'DELETE': return styles.methodDelete;
    case 'PATCH': return styles.methodPatch;
    default: return styles.methodGet;
  }
};
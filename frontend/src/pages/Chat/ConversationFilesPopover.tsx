import React, { useEffect, useState } from 'react';
import { chatService, ConversationFile } from '../../services/api';
import { describeRequestError } from '../../utils/secureLogger';
import { Alert, Icon, IconButton, Popover, Spinner } from '../../components/ui';
import ConversationFileCard, { FileCardInfo } from './ConversationFileCard';
import { formatMessageTime } from './chatFormat';
import styles from './ConversationFilesPopover.module.css';
interface ConversationFilesPopoverProps {
  anchorEl: HTMLElement;
  conversationId: number;
  deletedFileIds: ReadonlySet<number>;
  onClose: () => void;
  onDownload: (file: FileCardInfo) => void;
  onDelete: (file: FileCardInfo, anchor: HTMLElement) => void;
  onPreview: (file: FileCardInfo) => void;
}
const ORIGIN_LABELS: Record<ConversationFile['origin'], string> = {
  user: '你上傳',
  assistant: 'AI 建立',
};
export const ConversationFilesPopover: React.FC<ConversationFilesPopoverProps> = ({
  anchorEl,
  conversationId,
  deletedFileIds,
  onClose,
  onDownload,
  onDelete,
  onPreview,
}) => {
  const [files, setFiles] = useState<ConversationFile[] | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    chatService.listConversationFiles(conversationId)
      .then((list) => {
        if (active) setFiles(list);
      })
      .catch((err) => {
        console.warn('載入對話檔案失敗', describeRequestError(err));
        if (active) setError('無法載入這個對話的檔案，請稍後再試');
      });
    return () => {
      active = false;
    };
  }, [conversationId]);
  const visible = (files || []).filter((file) => !deletedFileIds.has(file.id));
  const now = new Date();
  return (
    <Popover open anchorEl={anchorEl} onClose={onClose} aria-label="對話檔案">
      <div className={styles.header}>
        <h2 className={styles.title}>對話檔案</h2>
        <IconButton size="sm" onClick={onClose} aria-label="關閉對話檔案">
          <Icon name="close" size={16} />
        </IconButton>
      </div>
      <div className={styles.body}>
        {error && <Alert severity="error">{error}</Alert>}
        {!error && files === null && (
          <div className={styles.loading}>
            <Spinner size={18} color="var(--color-primary)" />
            <span>載入中…</span>
          </div>
        )}
        {files !== null && visible.length === 0 && <p className={styles.empty}>這個對話還沒有檔案。</p>}
        {visible.length > 0 && (
          <ul className={styles.list} role="list">
            {visible.map((file) => {
              const created = file.created_at ? formatMessageTime(file.created_at, now) : null;
              return (
                <li key={file.id} className={styles.item}>
                  <ConversationFileCard file={file} deleted={false} onDownload={onDownload} onDelete={onDelete} onPreview={onPreview} />
                  <span className={styles.details}>
                    <span>#{file.id}</span>
                    {file.version > 1 && <span>第 {file.version} 版</span>}
                    <span>{ORIGIN_LABELS[file.origin]}</span>
                    {created && <span>{created.label}</span>}
                  </span>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </Popover>
  );
};
export default ConversationFilesPopover;
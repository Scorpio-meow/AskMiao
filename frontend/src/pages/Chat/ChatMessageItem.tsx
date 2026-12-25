import React, { memo, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { ChatMessageItemProps, ResearchTraceStep } from './types';
import ThinkBlock from './ThinkBlock';
import SourceBadges from './SourceBadges';
import ResearchTraceBlock from './ResearchTraceBlock';
import PlanChecklist from './PlanChecklist';
import ToolApprovalCard from './ToolApprovalCard';
import QuestionCard from './QuestionCard';
import ErrorBoundary from '../../components/ErrorBoundary';
import MarkdownContent, { PlainAnswer } from './MarkdownContent';
import ConversationFileCard from './ConversationFileCard';
import { describeAttachmentType, formatMessageTime, isImageAttachment, splitThinkContent } from './chatFormat';
import { Tooltip, IconButton, Icon, Button, useModalDialog } from '../../components/ui';
import markUrl from '../../assets/brand/askmiao-mark.png';
import styles from './ChatMessageItem.module.css';
const NO_TRACE: ResearchTraceStep[] = [];
const ImageLightbox: React.FC<{ src: string; alt: string; onClose: () => void }> = ({ src, alt, onClose }) => {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const dialogHandlers = useModalDialog(dialogRef, true, onClose);
  return createPortal(
    <dialog
      ref={dialogRef}
      aria-label={`圖片預覽：${alt}`}
      className={styles.lightboxDialog}
      {...dialogHandlers}
    >
      <img src={src} alt={alt} className={styles.lightboxImage} />
      <button type="button" className={styles.lightboxClose} onClick={onClose} aria-label="關閉圖片預覽">
        <Icon name="close" size={20} />
      </button>
    </dialog>,
    document.body
  );
};
const ChatMessageItemView: React.FC<ChatMessageItemProps> = ({
  message,
  thinkId,
  isStreaming,
  entering = false,
  isThinkingOpen,
  deferRendering,
  onToggleThinking,
  onCopyMessage,
  onRetry,
  deletedFileIds,
  onDownloadFile,
  onDeleteFile,
  onPreviewFile,
}) => {
  const isUser = message.is_user;
  const { thinkContent, mainContent } = useMemo(() => splitThinkContent(message.content || ''), [message.content]);
  const [lightboxImg, setLightboxImg] = useState<{ src: string; alt: string } | null>(null);
  const trace = message.research_trace || NO_TRACE;
  const attachments = message.attachments || [];
  const files = message.files || [];
  const hasTrace = trace.length > 0;
  const hasText = Boolean(mainContent.trim());
  const isSettled = Boolean(message.error || message.stopped || message.disconnected);
  const isLive = isStreaming && !isSettled;
  const isWaitingForUser = Boolean(message.pending_approval || message.pending_question);
  const isWorkingQuietly = isLive && !hasText && !isWaitingForUser && !trace.some((step) => step.status === 'running');
  const isEmptyAnswer = !isStreaming && !isSettled && !hasText && files.length === 0;
  const timestamp = message.created_at ? formatMessageTime(message.created_at, new Date()) : null;
  const attachmentGallery = attachments.length > 0 && (
    <div className={styles.attachmentGallery}>
      {attachments.map((att, idx) => {
        const name = att.filename || '圖片';
        if (isImageAttachment(att) && att.data_url) {
          const src = att.data_url;
          return (
            <button
              key={idx}
              type="button"
              className={styles.imageButton}
              onClick={() => setLightboxImg({ src, alt: name })}
              aria-label={`放大圖片：${name}`}
            >
              <img src={src} alt="" className={styles.messageImage} />
            </button>
          );
        }
        if (att.file_id) {
          return (
            <ConversationFileCard
              key={idx}
              file={{ id: att.file_id, filename: att.filename, size_bytes: att.file_size }}
              deleted={deletedFileIds.has(att.file_id)}
              onDownload={onDownloadFile}
              onDelete={onDeleteFile}
              onPreview={onPreviewFile}
            />
          );
        }
        return (
          <div key={idx} className={styles.fileCard}>
            <span className={styles.fileBadge}>{describeAttachmentType(att.filename || '').label}</span>
            <span className={styles.fileName}>{att.filename}</span>
          </div>
        );
      })}
    </div>
  );
  const footer = (
    <div className={styles.footer}>
      {timestamp && message.created_at && (
        <time className={styles.meta} dateTime={message.created_at} title={timestamp.full}>
          {timestamp.label}
        </time>
      )}
      {!isUser && message.model_name && <span className={`${styles.meta} ${styles.modelName}`}>{message.model_name}</span>}
      {hasText && (
        <Tooltip title="複製訊息內容">
          <IconButton
            size="sm"
            onClick={() => onCopyMessage(mainContent)}
            className={styles.copyButton}
            aria-label="複製訊息內容"
          >
            <Icon name="copy" size={15} />
          </IconButton>
        </Tooltip>
      )}
    </div>
  );
  return (
    <div className={`${styles.row} ${isUser ? styles.rowUser : styles.rowAssistant} ${deferRendering ? styles.deferred : ''} ${entering ? styles.rowEnter : ''}`} data-entering={entering || undefined}>
      {isUser ? (
        <div className={styles.userColumn}>
          <div className={styles.userBubble}>
            <span className="sr-only">你說：</span>
            {attachmentGallery}
            {mainContent && <div className={styles.userText}>{mainContent}</div>}
          </div>
          {footer}
        </div>
      ) : (
        <>
          <span className={`${styles.assistantMark} ${isLive ? styles.assistantMarkLive : ''}`} aria-hidden="true">
            <img src={markUrl} alt="" width="20" height="20" />
          </span>
          <div className={styles.assistantColumn}>
            <span className="sr-only">AI 回覆：</span>
            {attachmentGallery}
            {message.plan && message.plan.length > 0 && (
              <PlanChecklist plan={message.plan} isStreaming={isLive} />
            )}
            {hasTrace && (
              <ResearchTraceBlock trace={trace} hasContent={hasText} isStreaming={isStreaming} />
            )}
            {isStreaming && message.pending_approval && (
              <ToolApprovalCard key={message.pending_approval.approval_id} approval={message.pending_approval} />
            )}
            {isStreaming && message.pending_question && (
              <QuestionCard key={message.pending_question.question_id} question={message.pending_question} />
            )}
            {thinkContent && (
              <ThinkBlock thinkContent={thinkContent} isOpen={isThinkingOpen} onToggle={() => onToggleThinking(thinkId)} />
            )}
            {hasText && (
              <ErrorBoundary fallback={<PlainAnswer content={mainContent} />}>
                <MarkdownContent content={mainContent} citations={message.sources_detail} streaming={isLive} />
              </ErrorBoundary>
            )}
            {isWorkingQuietly && (
              <div className={styles.pending} role="status">
                <span className={styles.typingDots} aria-hidden="true">
                  <span />
                  <span />
                  <span />
                </span>
                <span>{hasTrace ? 'AI 正在整理下一步...' : 'AI 正在分析你的問題...'}</span>
              </div>
            )}
            {isEmptyAnswer && (
              <div className={styles.stoppedNote}>
                <Icon name="info" size={14} />
                <span>這次沒有產生回答。</span>
                {onRetry && (
                  <button type="button" className={styles.noteAction} onClick={() => onRetry(message)}>
                    重新傳送
                  </button>
                )}
              </div>
            )}
            {message.truncated && (
              <div className={styles.stoppedNote}>
                <Icon name="info" size={14} />
                <span>這則回答達到模型的輸出長度上限，內容可能不完整。</span>
              </div>
            )}
            {message.incomplete && (
              <div className={styles.stoppedNote}>
                <Icon name="info" size={14} />
                <span>
                  產生途中模型連線中斷，這則回答可能不完整{message.error_id ? `（錯誤代碼：${message.error_id}）` : ''}。
                </span>
                {onRetry && (
                  <button type="button" className={styles.noteAction} onClick={() => onRetry(message)}>
                    重新產生
                  </button>
                )}
              </div>
            )}
            {message.disconnected && (
              <div className={styles.stoppedNote}>
                <Icon name="info" size={14} />
                <span>連線中斷，回答可能仍在伺服器上繼續產生。按「重新連線」接回。</span>
                {onRetry && (
                  <button type="button" className={styles.noteAction} onClick={() => onRetry(message)}>
                    重新連線
                  </button>
                )}
              </div>
            )}
            {message.error && (
              <div className={styles.errorBlock}>
                <Icon name="error" size={17} className={styles.errorIcon} />
                <span className={styles.errorText}>{message.error}</span>
                {onRetry && (
                  <Button size="sm" variant="outline" onClick={() => onRetry(message)} startIcon={<Icon name="refresh" size={14} />}>
                    重新傳送
                  </Button>
                )}
              </div>
            )}
            {message.stopped && (
              <div className={styles.stoppedNote}>
                <Icon name="info" size={14} />
                <span>已停止產生。這則回答沒有被儲存，重新整理後不會出現。</span>
                {onRetry && (
                  <button type="button" className={styles.noteAction} onClick={() => onRetry(message)}>
                    重新產生
                  </button>
                )}
              </div>
            )}
            {files.length > 0 && (
              <div className={styles.attachmentGallery} role="list" aria-label="這則回答的檔案">
                {files.map((event, idx) => (
                  <div role="listitem" key={`${event.action}-${event.file.id}-${idx}`}>
                    <ConversationFileCard
                      file={event.file}
                      action={event.action}
                      deleted={event.action === 'deleted' || deletedFileIds.has(event.file.id)}
                      onDownload={onDownloadFile}
                      onDelete={onDeleteFile}
                      onPreview={onPreviewFile}
                    />
                  </div>
                ))}
              </div>
            )}
            <SourceBadges sources={message.sources} sourcesDetail={message.sources_detail} />
            {footer}
          </div>
        </>
      )}
      {lightboxImg && (
        <ImageLightbox src={lightboxImg.src} alt={lightboxImg.alt} onClose={() => setLightboxImg(null)} />
      )}
    </div>
  );
};
export const ChatMessageItem = memo(ChatMessageItemView);
export default ChatMessageItem;
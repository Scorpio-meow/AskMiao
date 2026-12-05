import React, { useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { ChatSidebarProps } from './types';
import { groupConversations } from './chatFormat';
import { Button, IconButton, Tooltip, Icon, Spinner, useModalDialog, usePresence } from '../../components/ui';
import styles from './ChatSidebar.module.css';
const SKELETON_ROWS = 5;
const NEW_ROW_SETTLE_MS = 800;
export const ChatSidebar: React.FC<ChatSidebarProps> = ({
  id,
  open,
  onClose,
  conversations,
  currentConversation,
  generatingConversationId,
  generatingNeedsReply,
  unreadConversationIds,
  onSelectConversation,
  onNewConversation,
  onDeleteConversation,
  loading,
  loadError,
  onRetryLoad,
}) => {
  const drawerRef = useRef<HTMLDialogElement>(null);
  const drawerMounted = usePresence(open, drawerRef);
  const drawerHandlers = useModalDialog(drawerRef, drawerMounted, open ? onClose : undefined);
  const [knownIds, setKnownIds] = useState<ReadonlySet<number> | null>(null);
  const [sawLoading, setSawLoading] = useState(loading);
  if (loading && !sawLoading) setSawLoading(true);
  if (sawLoading && !loading && !loadError && knownIds === null) {
    setKnownIds(new Set(conversations.map((conv) => conv.id)));
  }
  useEffect(() => {
    if (!knownIds || conversations.every((conv) => knownIds.has(conv.id))) return;
    const timer = setTimeout(() => setKnownIds(new Set(conversations.map((conv) => conv.id))), NEW_ROW_SETTLE_MS);
    return () => clearTimeout(timer);
  }, [conversations, knownIds]);
  useEffect(() => {
    if (!open) return;
    const desktopQuery = window.matchMedia('(min-width: 900px)');
    const handleChange = () => {
      if (desktopQuery.matches) onClose();
    };
    desktopQuery.addEventListener('change', handleChange);
    return () => desktopQuery.removeEventListener('change', handleChange);
  }, [open, onClose]);
  const groupIdPrefix = useId();
  const groups = groupConversations(conversations, new Date());
  const renderContent = (inDrawer: boolean) => (
    <div className={styles.sidebarInner}>
      <div className={styles.sidebarTop}>
        <Button
          fullWidth
          variant="secondary"
          className={styles.newButton}
          startIcon={<Icon name="add" size={17} />}
          onClick={() => {
            onNewConversation();
            if (inDrawer) onClose();
          }}
        >
          開啟新對話
        </Button>
        {inDrawer && (
          <IconButton size="md" onClick={onClose} aria-label="關閉對話清單">
            <Icon name="close" size={20} />
          </IconButton>
        )}
      </div>
      <nav className={styles.listArea} aria-label="歷史對話" aria-busy={loading || undefined}>
        {loadError ? (
          <div className={styles.errorState} role="alert">
            <span>{loadError}</span>
            <Button size="sm" variant="outline" onClick={onRetryLoad} startIcon={<Icon name="refresh" size={14} />}>
              重新載入
            </Button>
          </div>
        ) : loading && conversations.length === 0 ? (
          <>
            <ul className={styles.skeletonList} aria-hidden="true">
              {Array.from({ length: SKELETON_ROWS }, (_, idx) => (
                <li key={idx} className={styles.skeletonRow} style={{ '--i': idx } as React.CSSProperties} />
              ))}
            </ul>
            <span className="sr-only">正在載入對話清單...</span>
          </>
        ) : conversations.length === 0 ? (
          <div className={styles.emptyState}>
            <Icon name="chat" size={20} className={styles.emptyIcon} />
            <p className={styles.emptyTitle}>尚無歷史對話</p>
            <p className={styles.emptyText}>傳送第一個問題後，對話會出現在這裡。</p>
          </div>
        ) : (
          groups.map((group) => {
            const labelId = `${groupIdPrefix}-${inDrawer ? 'drawer' : 'side'}-${group.key}`;
            return (
              <section key={group.key} className={styles.group}>
                <p className={styles.groupLabel} id={labelId}>{group.label}</p>
                <ul className={styles.conversationList} aria-labelledby={labelId}>
                  {group.conversations.map((conv, idx) => {
                    const isSelected = currentConversation?.id === conv.id;
                    const title = conv.title || '未命名對話';
                    const isNew = knownIds !== null && !knownIds.has(conv.id);
                    const isGenerating = generatingConversationId === conv.id;
                    const isUnread = !isGenerating && unreadConversationIds.has(conv.id);
                    return (
                      <li
                        key={conv.id ? `conv-${conv.id}` : `conv-${idx}`}
                        className={`${styles.conversationItem} ${isSelected ? styles.conversationSelected : ''} ${isNew ? styles.conversationNew : ''}`}
                      >
                        <button
                          type="button"
                          className={styles.conversationButton}
                          onClick={() => {
                            onSelectConversation(conv.id);
                            if (inDrawer) onClose();
                          }}
                          aria-current={isSelected ? 'true' : undefined}
                          title={title}
                        >
                          <span className={styles.conversationTitle}>{title}</span>
                          {isGenerating && !generatingNeedsReply && (
                            <span className={styles.conversationStatus}>
                              <Spinner size={12} />
                              <span className="sr-only">正在產生回答</span>
                            </span>
                          )}
                          {isGenerating && generatingNeedsReply && (
                            <span className={styles.conversationStatus}>
                              <span className={styles.waitingDot} aria-hidden="true" />
                              <span className="sr-only">等你回應</span>
                            </span>
                          )}
                          {isUnread && (
                            <span className={styles.conversationStatus}>
                              <span className={styles.unreadDot} aria-hidden="true" />
                              <span className="sr-only">有新的回答</span>
                            </span>
                          )}
                        </button>
                        <Tooltip title="刪除此對話" className={styles.deleteSlot}>
                          <IconButton
                            size="sm"
                            onClick={(e) => {
                              e.stopPropagation();
                              onDeleteConversation(conv.id, e.currentTarget);
                            }}
                            className={styles.deleteButton}
                            aria-label={`刪除對話「${title}」`}
                          >
                            <Icon name="delete" size={15} />
                          </IconButton>
                        </Tooltip>
                      </li>
                    );
                  })}
                </ul>
              </section>
            );
          })
        )}
      </nav>
    </div>
  );
  return (
    <>
      <aside className={styles.desktopSidebar} aria-label="對話清單">
        {renderContent(false)}
      </aside>
      {drawerMounted &&
        createPortal(
          <dialog
            ref={drawerRef}
            id={id}
            className={styles.mobileDrawer}
            aria-label="對話清單"
            data-state={open ? 'open' : 'closed'}
            inert={!open || undefined}
            {...drawerHandlers}
          >
            {renderContent(true)}
          </dialog>,
          document.body
        )}
    </>
  );
};
export default ChatSidebar;
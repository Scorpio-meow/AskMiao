import React, { useState, useEffect, useCallback, useMemo, useRef, useId, useSyncExternalStore } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import { chatService, ChatConnectionOption, ChatMode, ChatSendError, Conversation, HTTP_CONFLICT, Message } from '../../services/api';
import { useChat } from '../../hooks/useChat';
import { draftKeyFor, getChatSession, moveDraft, NEW_DRAFT_KEY, readDraft, reconnectRun, subscribeDrafts, writeDraft } from '../../services/chatSession';
import { useDocumentTitle } from '../../hooks/useDocumentTitle';
import { copyText } from '../../utils/clipboard';
import { saveBlob } from '../../utils/saveBlob';
import { describeRequestError } from '../../utils/secureLogger';
import { SnackbarState, WaitingFor } from './types';
import ChatSidebar from './ChatSidebar';
import ChatHeader, { choiceKey, parseChoice } from './ChatHeader';
import { REASONING_EFFORT_OPTIONS, resolveReasoningEffort } from '../../utils/reasoningEffort';
import ChatMessageList from './ChatMessageList';
import ChatInputArea from './ChatInputArea';
import ConversationFilesPopover from './ConversationFilesPopover';
import FilePreviewPanel from '../../components/FilePreviewPanel';
import type { FileCardInfo } from './ConversationFileCard';
import { canAnswerInPlace, findRetryQuestion } from './chatFormat';
import { runViewTransition } from '../../utils/viewTransition';
import { Snackbar, Alert, Button, ConfirmPopover, Icon } from '../../components/ui';
import styles from './Chat.module.css';
const describeSendError = (err: unknown): string => {
  if (err instanceof TypeError) return '無法連線到伺服器，請檢查網路後再試';
  if (err instanceof Error && err.message) return err.message;
  return '請稍後再試';
};
const isConflict = (err: unknown): boolean => err instanceof ChatSendError && err.status === HTTP_CONFLICT;
const isNotFound = (err: unknown): boolean => (err as { response?: { status?: number } })?.response?.status === 404;
const CHAT_PATH = '/chat';
const SNACKBAR_ORIGIN = { vertical: 'top', horizontal: 'center' } as const;
const ERROR_SNACKBAR_MS = 6000;
const SNACKBAR_MS = 3000;
const UNTITLED_CONVERSATION = '未命名對話';
const conversationPath = (conversationId: number) => `${CHAT_PATH}/${conversationId}`;
const parseConversationId = (value: string | undefined): number | null => {
  const id = Number(value);
  return value && Number.isInteger(id) && id > 0 ? id : null;
};
const MODEL_STORAGE_KEY = 'askmiao_selected_model';
const REASONING_EFFORT_STORAGE_KEY = 'askmiao_reasoning_effort';
const CHAT_MODE_STORAGE_KEY = 'askmiao_chat_mode';
const ALLOW_WEB_STORAGE_KEY = 'askmiao_allow_web';
const readStorage = (key: string): string | null => {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
};
const writeStorage = (key: string, value: string) => {
  try {
    localStorage.setItem(key, value);
  } catch (e) {
    console.warn('Failed to save preference to localStorage', e);
  }
};
export const ChatPage: React.FC = () => {
  const location = useLocation();
  const navigate = useNavigate();
  const params = useParams();
  const urlConversationId = parseConversationId(params.conversationId);
  const hasInvalidConversationId = params.conversationId !== undefined && urlConversationId === null;
  const viewIdRef = useRef<number | null>(null);
  const shownIdRef = useRef<number | null>(null);
  const routeReadyRef = useRef(false);
  const sidebarId = useId();
  const [thinkOpenArr, setThinkOpenArr] = useState<Record<number | string, boolean>>({});
  const [connections, setConnections] = useState<ChatConnectionOption[] | null>(null);
  const [selectedChoice, setSelectedChoice] = useState(() => readStorage(MODEL_STORAGE_KEY) || '');
  const [reasoningEffort, setReasoningEffort] = useState<string>(() => {
    const saved = readStorage(REASONING_EFFORT_STORAGE_KEY);
    return REASONING_EFFORT_OPTIONS.some((opt) => opt.value === saved) ? saved! : 'medium';
  });
  const [chatMode, setChatMode] = useState<ChatMode>(() => (readStorage(CHAT_MODE_STORAGE_KEY) === 'agent' ? 'agent' : 'research'));
  const [allowWeb, setAllowWeb] = useState(() => readStorage(ALLOW_WEB_STORAGE_KEY) !== 'false');
  const [webSearchEnabled, setWebSearchEnabled] = useState(false);
  const [modelsLoading, setModelsLoading] = useState(false);
  const [modelsError, setModelsError] = useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [pendingDelete, setPendingDelete] = useState<{ conversation: Conversation; anchor: HTMLElement } | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [filesAnchor, setFilesAnchor] = useState<HTMLElement | null>(null);
  const [pendingFileDelete, setPendingFileDelete] = useState<{ file: FileCardInfo; anchor: HTMLElement } | null>(null);
  const [preview, setPreview] = useState<{ file: FileCardInfo; conversationId: number | undefined } | null>(null);
  const [deletingFile, setDeletingFile] = useState(false);
  const [removedFileIds, setRemovedFileIds] = useState<ReadonlySet<number>>(() => new Set());
  const [snackbar, setSnackbar] = useState<SnackbarState>({
    open: false,
    message: '',
    severity: 'info',
    key: 0,
  });
  const showSnackbar = useCallback((message: string, severity: SnackbarState['severity']) => {
    setSnackbar((prev) => ({ open: true, message, severity, key: prev.key + 1 }));
  }, []);
  const {
    conversationsLoading,
    conversationsError,
    conversationLoading,
    loadingMore,
    busy,
    streamingHere,
    streamingKey,
    run,
    unreadConversationIds,
    conversations,
    currentConversation,
    messages,
    hasMoreMessages,
    fetchConversations,
    fetchConversation,
    loadMoreMessages,
    sendChatMessage,
    stopGenerating,
    deleteConversation,
    startNewConversation,
    adoptConversation,
  } = useChat((message) => showSnackbar(message, 'error'));
  const isEmptyThread = messages.length === 0 && !conversationLoading;
  const draftKey = draftKeyFor(currentConversation?.id ?? null);
  const draft = useSyncExternalStore(subscribeDrafts, () => readDraft(draftKey));
  const setDraftText = useCallback((text: string) => {
    writeDraft(draftKey, { ...readDraft(draftKey), text });
  }, [draftKey]);
  const lastMessage = messages[messages.length - 1];
  const unansweredQuestion = !conversationLoading && !streamingHere && lastMessage?.is_user && lastMessage.id !== undefined ? lastMessage : null;
  const runWaitingFor: WaitingFor | null = !busy || !run
    ? null
    : run.botMessage.pending_question ? 'question' : run.botMessage.pending_approval ? 'approval' : null;
  const waitingFor = streamingHere ? runWaitingFor : null;
  const [focusSignal, setFocusSignal] = useState(0);
  const busyElsewhere = busy && !streamingHere && run
    ? { title: run.title || UNTITLED_CONVERSATION, conversationId: run.conversationId, waitingFor: runWaitingFor }
    : null;
  useEffect(() => {
    shownIdRef.current = currentConversation?.id ?? null;
  });
  const previewFile = preview && preview.conversationId === currentConversation?.id ? preview.file : null;
  const previewSource = useMemo(() => (previewFile ? chatService.conversationFilePreview(previewFile) : null), [previewFile]);
  const openPreview = useCallback((file: FileCardInfo) => {
    setFilesAnchor(null);
    setPreview({ file, conversationId: currentConversation?.id });
  }, [currentConversation?.id]);
  useDocumentTitle(currentConversation?.title || '聊天');
  const deletedFileIds = useMemo(() => {
    const ids = new Set(removedFileIds);
    messages.forEach((m) => {
      (m.deleted_file_ids || []).forEach((fileId) => ids.add(fileId));
      (m.files || []).forEach((event) => {
        if (event.action === 'deleted') ids.add(event.file.id);
      });
    });
    return ids;
  }, [messages, removedFileIds]);
  const handleDownloadFile = useCallback(async (file: FileCardInfo) => {
    try {
      saveBlob(await chatService.downloadConversationFile(file.id), file.filename);
    } catch (err) {
      if (isNotFound(err)) {
        setRemovedFileIds((prev) => new Set(prev).add(file.id));
        showSnackbar(`「${file.filename}」已被刪除`, 'error');
      } else {
        showSnackbar(`無法下載「${file.filename}」，請稍後再試`, 'error');
      }
    }
  }, [showSnackbar]);
  const handleConfirmFileDelete = async () => {
    if (!pendingFileDelete) return;
    const file = pendingFileDelete.file;
    setDeletingFile(true);
    try {
      await chatService.deleteConversationFile(file.id);
      setRemovedFileIds((prev) => new Set(prev).add(file.id));
      showSnackbar(`已刪除「${file.filename}」`, 'success');
    } catch (err) {
      if (isNotFound(err)) {
        setRemovedFileIds((prev) => new Set(prev).add(file.id));
      }
      showSnackbar(isNotFound(err) ? `「${file.filename}」已被刪除` : `無法刪除「${file.filename}」，請稍後再試`, 'error');
    } finally {
      setDeletingFile(false);
      setPendingFileDelete(null);
    }
  };
  const selectedChoiceRef = useRef(selectedChoice);
  useEffect(() => {
    selectedChoiceRef.current = selectedChoice;
  }, [selectedChoice]);
  const loadAvailableModels = useCallback(async () => {
    setModelsLoading(true);
    try {
      const options = await chatService.getChatOptions();
      const choices = options.connections.flatMap((connection) => connection.models.map((model) => choiceKey(connection.id, model)));
      setConnections(options.connections);
      setModelsError(false);
      setWebSearchEnabled(options.web_search_enabled);
      if (!choices.includes(selectedChoiceRef.current)) {
        setSelectedChoice(choices[0] || '');
      }
    } catch (err) {
      console.warn('載入可用模型失敗', describeRequestError(err));
      setModelsError(true);
    } finally {
      setModelsLoading(false);
    }
  }, []);
  const handleSelectChoice = (choice: string) => {
    setSelectedChoice(choice);
    writeStorage(MODEL_STORAGE_KEY, choice);
  };
  const availableChoices = (connections || []).flatMap((connection) => connection.models.map((model) => choiceKey(connection.id, model)));
  const selectedModel = availableChoices.includes(selectedChoice) ? parseChoice(selectedChoice) : null;
  const effectiveReasoningEffort = resolveReasoningEffort(selectedModel?.model || '', reasoningEffort);
  const handleSelectChatMode = (mode: ChatMode) => {
    setChatMode(mode);
    writeStorage(CHAT_MODE_STORAGE_KEY, mode);
  };
  const handleToggleAllowWeb = () => {
    setAllowWeb(!allowWeb);
    writeStorage(ALLOW_WEB_STORAGE_KEY, String(!allowWeb));
  };
  const handleSelectReasoningEffort = (effort: string) => {
    setReasoningEffort(effort);
    writeStorage(REASONING_EFFORT_STORAGE_KEY, effort);
  };
  const handleToggleThinking = useCallback((id: number | string) => {
    setThinkOpenArr((prev) => ({
      ...prev,
      [id]: !prev[id],
    }));
  }, []);
  const handleCopyMessage = useCallback(async (text: string) => {
    const copied = await copyText(text);
    showSnackbar(copied ? '已複製內容至剪貼簿' : '無法自動複製，請手動選取文字後複製', copied ? 'success' : 'error');
  }, [showSnackbar]);
  const requireModel = () => {
    if (!selectedModel) {
      showSnackbar(modelsError ? '模型清單還沒載入，請先按「重新載入」' : '請先選擇模型；尚未設定 API 連線時，請到「個人資料」新增', 'error');
    }
    return selectedModel;
  };
  const reportSendFailure = (err: unknown) => {
    showSnackbar(`訊息沒有傳送：${describeSendError(err)}`, 'error');
    const openId = viewIdRef.current;
    if (isConflict(err) && openId !== null) {
      fetchConversation(openId).catch(() => undefined);
    }
  };
  const handleSend = async () => {
    if (busy) return;
    const toSend = draft.text;
    const toSendAttachments = draft.attachments;
    if (!toSend.trim() && toSendAttachments.length === 0) return;
    const model = requireModel();
    if (!model) return;
    const sentKey = draftKey;
    const startSending = () => {
      writeDraft(sentKey, { text: '', attachments: [] });
      return sendChatMessage({
        content: toSend,
        attachments: toSendAttachments,
        choice: model,
        reasoningEffort: effectiveReasoningEffort,
        mode: chatMode,
        allowWeb,
        retryMessageId: null,
      });
    };
    try {
      await (isEmptyThread ? runViewTransition('composer', startSending) : startSending());
    } catch (err) {
      const current = readDraft(sentKey);
      writeDraft(sentKey, {
        text: current.text || toSend,
        attachments: current.attachments.length > 0 ? current.attachments : toSendAttachments,
      });
      reportSendFailure(err);
    }
  };
  const answerQuestion = (question: Message) => {
    if (busy) return;
    const model = requireModel();
    if (!model) return;
    const inPlace = canAnswerInPlace(messages, question);
    sendChatMessage({
      content: question.content,
      attachments: inPlace ? [] : question.attachments || [],
      choice: model,
      reasoningEffort: effectiveReasoningEffort,
      mode: chatMode,
      allowWeb,
      retryMessageId: inPlace && question.id !== undefined ? question.id : null,
    }).catch(reportSendFailure);
  };
  const handleRetry = (failedMessage: Message) => {
    if (failedMessage.disconnected) {
      reconnectRun().catch(() => showSnackbar('還是連不上伺服器，請稍後再試', 'error'));
      return;
    }
    const question = failedMessage.is_user ? failedMessage : findRetryQuestion(messages, failedMessage);
    if (question) answerQuestion(question);
  };
  const retryRef = useRef(handleRetry);
  useEffect(() => {
    retryRef.current = handleRetry;
  });
  const handleStableRetry = useCallback((failedMessage: Message) => retryRef.current(failedMessage), []);
  const showConversation = useCallback(async (id: number) => {
    viewIdRef.current = id;
    try {
      await fetchConversation(id);
    } catch {
      if (viewIdRef.current !== id) return;
      const shownId = shownIdRef.current;
      viewIdRef.current = shownId;
      navigate(shownId === null ? CHAT_PATH : conversationPath(shownId), { replace: true });
    }
  }, [fetchConversation, navigate]);
  const selectConversationFromSidebar = (id: number) => {
    if (viewIdRef.current !== id) {
      viewIdRef.current = id;
      navigate(conversationPath(id));
    }
    if (isEmptyThread) {
      runViewTransition('composer', () => showConversation(id));
    } else {
      showConversation(id);
    }
  };
  const enterNewConversation = useCallback(() => {
    viewIdRef.current = null;
    startNewConversation();
  }, [startNewConversation]);
  const handleNewConversation = () => {
    const leavingConversation = viewIdRef.current !== null || urlConversationId !== null;
    if (isEmptyThread) {
      enterNewConversation();
    } else {
      runViewTransition('composer', enterNewConversation);
    }
    if (leavingConversation) navigate(CHAT_PATH);
    setFocusSignal((signal) => signal + 1);
  };
  const handleRequestDelete = (id: number, anchor: HTMLElement) => {
    const conversation = conversations.find((c) => c.id === id);
    setPendingDelete(conversation ? { conversation, anchor } : null);
  };
  const handleRequestFileDelete = useCallback((file: FileCardInfo, anchor: HTMLElement) => {
    setPendingFileDelete({ file, anchor });
  }, []);
  const handleConfirmDelete = async () => {
    if (!pendingDelete) return;
    const deletedId = pendingDelete.conversation.id;
    setDeleting(true);
    const ok = await deleteConversation(deletedId);
    setDeleting(false);
    setPendingDelete(null);
    if (!ok) return;
    if (viewIdRef.current === deletedId) {
      enterNewConversation();
      navigate(CHAT_PATH, { replace: true });
    }
    showSnackbar('對話已刪除', 'success');
  };
  useEffect(() => {
    queueMicrotask(() => {
      loadAvailableModels();
      fetchConversations();
    });
  }, [loadAvailableModels, fetchConversations]);
  useEffect(() => {
    const firstPass = !routeReadyRef.current;
    routeReadyRef.current = true;
    if (location.state?.prefillPrompt) {
      writeDraft(NEW_DRAFT_KEY, { ...readDraft(NEW_DRAFT_KEY), text: location.state.prefillPrompt });
      enterNewConversation();
      navigate(CHAT_PATH, { replace: true, state: {} });
      return;
    }
    if (location.state?.conversationId) {
      navigate(conversationPath(location.state.conversationId), { replace: true, state: {} });
      return;
    }
    if (hasInvalidConversationId) {
      navigate(CHAT_PATH, { replace: true });
      return;
    }
    if (firstPass && urlConversationId === null) {
      const session = getChatSession();
      const active = session.run?.status === 'streaming' ? session.run : null;
      if (active && active.conversationId !== null) {
        navigate(conversationPath(active.conversationId), { replace: true });
        showConversation(active.conversationId);
      } else if (!active || active.originView !== session.newViewToken) {
        enterNewConversation();
      }
      return;
    }
    if (urlConversationId === viewIdRef.current) return;
    if (urlConversationId === null) {
      enterNewConversation();
      return;
    }
    showConversation(urlConversationId);
  }, [location, urlConversationId, hasInvalidConversationId, navigate, showConversation, enterNewConversation]);
  const runKey = run?.key ?? null;
  const runConversationId = run?.conversationId ?? null;
  useEffect(() => {
    const session = getChatSession();
    const current = session.run;
    if (!current || current.conversationId === null) return;
    if (viewIdRef.current !== null || current.originView !== session.newViewToken) return;
    const conversationId = current.conversationId;
    viewIdRef.current = conversationId;
    moveDraft(NEW_DRAFT_KEY, draftKeyFor(conversationId));
    adoptConversation({ id: conversationId, title: current.title, created_at: current.startedAt, updated_at: current.startedAt });
    navigate(conversationPath(conversationId), { replace: true });
  }, [runKey, runConversationId, adoptConversation, navigate]);
  return (
    <div className={styles.chatContainer}>
      <ChatSidebar
        id={sidebarId}
        open={mobileSidebarOpen}
        onClose={() => {
          setMobileSidebarOpen(false);
          setPendingDelete(null);
        }}
        conversations={conversations}
        currentConversation={currentConversation}
        generatingConversationId={busy && run ? run.conversationId : null}
        generatingNeedsReply={runWaitingFor !== null}
        unreadConversationIds={unreadConversationIds}
        onSelectConversation={selectConversationFromSidebar}
        onNewConversation={handleNewConversation}
        onDeleteConversation={handleRequestDelete}
        loading={conversationsLoading}
        loadError={conversationsError}
        onRetryLoad={fetchConversations}
      />
      <div className={styles.mainArea} data-layout={isEmptyThread ? 'empty' : 'thread'}>
        <ChatHeader
          connections={connections || []}
          selectedChoice={selectedChoice}
          onSelectChoice={handleSelectChoice}
          reasoningEffort={effectiveReasoningEffort}
          onSelectReasoningEffort={handleSelectReasoningEffort}
          modelsLoading={modelsLoading}
          modelsError={modelsError}
          onRefreshModels={loadAvailableModels}
          currentConversation={currentConversation}
          onOpenSidebar={() => setMobileSidebarOpen(true)}
          sidebarOpen={mobileSidebarOpen}
          sidebarId={sidebarId}
          onOpenFiles={currentConversation ? setFilesAnchor : undefined}
        />
        {modelsError && (
          <Alert
            severity="error"
            className={styles.noModelsNotice}
            action={
              <Button size="sm" variant="outline" onClick={loadAvailableModels} loading={modelsLoading} startIcon={<Icon name="refresh" size={14} />}>
                重新載入
              </Button>
            }
          >
            無法載入模型清單，請檢查網路後再試。
          </Alert>
        )}
        {!modelsError && connections?.length === 0 && (
          <Alert severity="info" className={styles.noModelsNotice}>
            這個帳號還沒有可用的 AI 模型。請到<Link to="/profile">個人資料</Link>新增自己的 API 連線，或請管理員開放共用連線給你。
          </Alert>
        )}
        <ChatMessageList
          messages={messages}
          conversationLoading={conversationLoading}
          busy={busy}
          streamingKey={streamingKey}
          unanswered={unansweredQuestion !== null}
          loadingMore={loadingMore}
          hasMoreMessages={hasMoreMessages}
          onLoadMore={loadMoreMessages}
          thinkOpenArr={thinkOpenArr}
          onToggleThinking={handleToggleThinking}
          onCopyMessage={handleCopyMessage}
          onSelectPrompt={setDraftText}
          onRetry={handleStableRetry}
          deletedFileIds={deletedFileIds}
          onDownloadFile={handleDownloadFile}
          onDeleteFile={handleRequestFileDelete}
          onPreviewFile={openPreview}
        />
        <ChatInputArea
          value={draft.text}
          onChange={setDraftText}
          onSend={handleSend}
          onStop={stopGenerating}
          sending={busy}
          streamingHere={streamingHere}
          busyElsewhere={busyElsewhere}
          onOpenBusyConversation={selectConversationFromSidebar}
          waitingFor={waitingFor}
          focusSignal={focusSignal}
          attachments={draft.attachments}
          onAddAttachments={(newAtts) => {
            const current = readDraft(draftKey);
            writeDraft(draftKey, { ...current, attachments: [...current.attachments, ...newAtts] });
          }}
          onRemoveAttachment={(idx) => {
            const current = readDraft(draftKey);
            writeDraft(draftKey, { ...current, attachments: current.attachments.filter((_, i) => i !== idx) });
          }}
          onRejectAttachments={(message) => showSnackbar(message, 'error')}
          webSearchAvailable={webSearchEnabled}
          allowWeb={allowWeb}
          onToggleAllowWeb={handleToggleAllowWeb}
          chatMode={chatMode}
          onSelectChatMode={handleSelectChatMode}
        />
      </div>
      {previewFile && previewSource && (
        <FilePreviewPanel
          key={previewFile.id}
          placement="split"
          source={previewSource}
          onClose={() => setPreview(null)}
          onDownload={() => handleDownloadFile(previewFile)}
        />
      )}
      <ConfirmPopover
        open={Boolean(pendingDelete)}
        anchorEl={pendingDelete?.anchor ?? null}
        title="刪除這段對話？"
        description={`「${pendingDelete?.conversation.title || UNTITLED_CONVERSATION}」的所有訊息都會被刪除，刪除後無法復原。`}
        confirmLabel="刪除"
        destructive
        loading={deleting}
        onConfirm={handleConfirmDelete}
        onCancel={() => setPendingDelete(null)}
      />
      {filesAnchor && currentConversation && (
        <ConversationFilesPopover
          anchorEl={filesAnchor}
          conversationId={currentConversation.id}
          deletedFileIds={deletedFileIds}
          onClose={() => setFilesAnchor(null)}
          onDownload={handleDownloadFile}
          onDelete={handleRequestFileDelete}
          onPreview={openPreview}
        />
      )}
      <ConfirmPopover
        open={Boolean(pendingFileDelete)}
        anchorEl={pendingFileDelete?.anchor ?? null}
        title="刪除這個檔案？"
        description={`「${pendingFileDelete?.file.filename || ''}」會從這個對話中刪除，刪除後無法復原；同一檔案的其他版本不受影響。`}
        confirmLabel="刪除"
        destructive
        loading={deletingFile}
        onConfirm={handleConfirmFileDelete}
        onCancel={() => setPendingFileDelete(null)}
      />
      <Snackbar
        key={snackbar.key}
        open={snackbar.open}
        anchorOrigin={SNACKBAR_ORIGIN}
        autoHideDuration={snackbar.severity === 'error' ? ERROR_SNACKBAR_MS : SNACKBAR_MS}
        onClose={() => setSnackbar((prev) => ({ ...prev, open: false }))}
      >
        <Alert
          onClose={() => setSnackbar((prev) => ({ ...prev, open: false }))}
          severity={snackbar.severity}
        >
          {snackbar.message}
        </Alert>
      </Snackbar>
    </div>
  );
};
export default ChatPage;
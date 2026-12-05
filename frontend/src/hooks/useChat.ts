import { useState, useCallback, useEffect, useMemo, useRef, useSyncExternalStore } from 'react';
import api, { chatService, ChatAttachment, ChatMode, Conversation, Message } from '../services/api';
import {
  beginNewView,
  dropAfter,
  forgetConversation,
  getChatSession,
  isRunInView,
  mergeRunMessages,
  resumeConversation,
  savedRunMessageCount,
  setViewedConversation,
  startRun,
  stopRun,
  subscribeChatSession,
  withRunConversation,
} from '../services/chatSession';
export interface ModelChoice {
  connectionId: number;
  model: string;
}
export interface SendRequest {
  content: string;
  attachments: ChatAttachment[];
  choice: ModelChoice;
  reasoningEffort: string;
  mode: ChatMode;
  allowWeb: boolean;
  retryMessageId: number | null;
}
interface Thread {
  messages: Message[];
  serverCount: number;
  hasMore: boolean;
}
const INITIAL_PAGE_SIZE = 100;
const STOP_FAILED_MESSAGE = '無法停止回答，請再試一次';
const OLDER_PAGE_SIZE = 50;
const EMPTY_THREAD: Thread = { messages: [], serverCount: 0, hasMore: false };
const isAbortError = (err: any) => err?.name === 'CanceledError' || err?.name === 'AbortError';
const getErrorDetail = (err: any, fallback: string): string => {
  const detail = err?.response?.data?.detail;
  return typeof detail === 'string' && detail ? detail : fallback;
};
export function useChat(onError: (message: string) => void) {
  const session = useSyncExternalStore(subscribeChatSession, getChatSession);
  const run = session.run;
  const [conversationsLoading, setConversationsLoading] = useState(false);
  const [conversationsError, setConversationsError] = useState<string | null>(null);
  const [conversationLoading, setConversationLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const onErrorRef = useRef(onError);
  useEffect(() => {
    onErrorRef.current = onError;
  });
  const reportError = useCallback((message: string) => {
    onErrorRef.current(message);
  }, []);
  const [listedConversations, setListedConversations] = useState<Conversation[]>([]);
  const [openedConversation, setOpenedConversation] = useState<Conversation | null>(null);
  const [thread, setThread] = useState<Thread>(EMPTY_THREAD);
  const loadConversationAbortRef = useRef<AbortController | null>(null);
  const loadConversationsAbortRef = useRef<AbortController | null>(null);
  const viewTokenRef = useRef(0);
  const openedConversationId = openedConversation?.id ?? null;
  const runInView = isRunInView(run, openedConversationId, session.newViewToken);
  const busy = run?.status === 'streaming';
  const streamingHere = busy && runInView;
  const messages = useMemo(
    () => (runInView ? mergeRunMessages(thread.messages, run) : thread.messages),
    [runInView, thread.messages, run]
  );
  const conversations = useMemo(() => withRunConversation(listedConversations, run), [listedConversations, run]);
  const currentConversation = useMemo(
    () => (openedConversation ? listedConversations.find((conversation) => conversation.id === openedConversation.id) ?? openedConversation : null),
    [listedConversations, openedConversation]
  );
  const fetchConversations = useCallback(async (): Promise<Conversation[]> => {
    loadConversationsAbortRef.current?.abort();
    const abortController = new AbortController();
    loadConversationsAbortRef.current = abortController;
    setConversationsLoading(true);
    setConversationsError(null);
    try {
      const response = await api.get<Conversation[]>('/chat/conversations', {
        signal: abortController.signal
      });
      setListedConversations(response.data);
      return response.data;
    } catch (err: any) {
      if (isAbortError(err)) {
        return [];
      }
      setConversationsError(getErrorDetail(err, '無法載入對話清單'));
      return [];
    } finally {
      if (loadConversationsAbortRef.current === abortController) {
        loadConversationsAbortRef.current = null;
        setConversationsLoading(false);
      }
    }
  }, []);
  const fetchConversation = useCallback(async (conversationId: number): Promise<Conversation | null> => {
    loadConversationAbortRef.current?.abort();
    const abortController = new AbortController();
    loadConversationAbortRef.current = abortController;
    viewTokenRef.current += 1;
    setConversationLoading(true);
    try {
      const convResp = await api.get<Conversation>(`/chat/conversations/${conversationId}`, {
        signal: abortController.signal
      });
      const loadMessages = async (): Promise<Message[]> => {
        const response = await api.get<Message[]>(
          `/chat/conversations/${conversationId}/messages?limit=${INITIAL_PAGE_SIZE}&offset=0`,
          { signal: abortController.signal }
        );
        return response.data || [];
      };
      let fetchedMessages = await loadMessages();
      if (fetchedMessages[fetchedMessages.length - 1]?.is_user) {
        const following = await resumeConversation(conversationId).catch(() => false);
        if (abortController.signal.aborted) return null;
        if (!following) fetchedMessages = await loadMessages();
      }
      setOpenedConversation(convResp.data);
      setThread({
        messages: fetchedMessages,
        serverCount: fetchedMessages.length,
        hasMore: fetchedMessages.length === INITIAL_PAGE_SIZE,
      });
      return convResp.data;
    } catch (err: any) {
      if (isAbortError(err)) {
        return null;
      }
      reportError(getErrorDetail(err, '無法載入這段對話，請稍後再試'));
      throw err;
    } finally {
      if (loadConversationAbortRef.current === abortController) {
        loadConversationAbortRef.current = null;
        setConversationLoading(false);
      }
    }
  }, [reportError]);
  const loadMoreMessages = useCallback(async () => {
    if (!openedConversation || loadingMore || !thread.hasMore) return;
    const viewToken = viewTokenRef.current;
    const offset = thread.serverCount + (runInView ? savedRunMessageCount(thread.messages, run) : 0);
    setLoadingMore(true);
    try {
      const response = await api.get<Message[]>(
        `/chat/conversations/${openedConversation.id}/messages?limit=${OLDER_PAGE_SIZE}&offset=${offset}`
      );
      if (viewTokenRef.current !== viewToken) return;
      const olderMessages = response.data || [];
      setThread(prev => ({
        messages: [...olderMessages, ...prev.messages],
        serverCount: prev.serverCount + olderMessages.length,
        hasMore: olderMessages.length === OLDER_PAGE_SIZE,
      }));
    } catch (err: any) {
      if (!isAbortError(err)) {
        reportError(getErrorDetail(err, '無法載入更早的訊息'));
      }
    } finally {
      setLoadingMore(false);
    }
  }, [openedConversation, loadingMore, thread, runInView, run, reportError]);
  const sendChatMessage = useCallback(async (request: SendRequest) => {
    if (!request.content.trim() && request.attachments.length === 0 && request.retryMessageId === null) return;
    const settled = getChatSession().run;
    if (settled?.status === 'streaming') return;
    const retryMessageId = request.retryMessageId;
    if ((settled && runInView) || retryMessageId !== null) {
      setThread(prev => {
        const merged = settled && runInView ? mergeRunMessages(prev.messages, settled) : prev.messages;
        const kept = retryMessageId !== null ? dropAfter(merged, retryMessageId) : merged;
        const savedCount = (list: Message[]) => list.filter((message) => message.id !== undefined).length;
        return {
          ...prev,
          messages: kept,
          serverCount: prev.serverCount + savedCount(kept) - savedCount(prev.messages),
        };
      });
    }
    await startRun({
      content: request.content,
      attachments: request.attachments,
      conversationId: openedConversationId,
      conversationTitle: currentConversation?.title ?? null,
      connectionId: request.choice.connectionId,
      model: request.choice.model,
      reasoningEffort: request.reasoningEffort,
      mode: request.mode,
      allowWeb: request.allowWeb,
      retryMessageId,
    });
  }, [runInView, openedConversationId, currentConversation]);
  const stopGenerating = useCallback(() => {
    stopRun().catch(() => reportError(STOP_FAILED_MESSAGE));
  }, [reportError]);
  const startNewConversation = useCallback(() => {
    loadConversationAbortRef.current?.abort();
    viewTokenRef.current += 1;
    beginNewView();
    setOpenedConversation(null);
    setThread(EMPTY_THREAD);
  }, []);
  const adoptConversation = useCallback((conversation: Conversation) => {
    setOpenedConversation(conversation);
  }, []);
  const deleteConversation = useCallback(async (conversationId: number): Promise<boolean> => {
    try {
      await chatService.deleteConversation(conversationId);
      forgetConversation(conversationId);
      setListedConversations(prev => prev.filter(c => c.id !== conversationId));
      return true;
    } catch (err: any) {
      reportError(getErrorDetail(err, '刪除對話失敗，請稍後再試'));
      return false;
    }
  }, [reportError]);
  useEffect(() => {
    setViewedConversation(openedConversationId);
    return () => setViewedConversation(null);
  }, [openedConversationId]);
  const refresh = session.refresh;
  const seenRefreshRef = useRef(refresh);
  useEffect(() => {
    if (seenRefreshRef.current === refresh) return;
    seenRefreshRef.current = refresh;
    fetchConversations();
    if (refresh && refresh.conversationId === openedConversationId) {
      fetchConversation(refresh.conversationId).catch(() => undefined);
    }
  }, [refresh, openedConversationId, fetchConversation, fetchConversations]);
  const runPhase = run ? `${run.key}:${run.started ? 'started' : 'pending'}:${run.status}` : '';
  const seenRunPhaseRef = useRef(runPhase);
  useEffect(() => {
    if (seenRunPhaseRef.current === runPhase) return;
    seenRunPhaseRef.current = runPhase;
    const current = getChatSession().run;
    if (current && (current.started || current.status !== 'streaming')) {
      fetchConversations();
    }
  }, [runPhase, fetchConversations]);
  return {
    conversationsLoading,
    conversationsError,
    conversationLoading,
    loadingMore,
    busy,
    streamingHere,
    streamingKey: streamingHere && run ? run.botMessage.client_key ?? null : null,
    run,
    unreadConversationIds: session.unread,
    conversations,
    currentConversation,
    messages,
    hasMoreMessages: thread.hasMore,
    fetchConversations,
    fetchConversation,
    loadMoreMessages,
    sendChatMessage,
    stopGenerating,
    deleteConversation,
    startNewConversation,
    adoptConversation
  };
}
export default useChat;
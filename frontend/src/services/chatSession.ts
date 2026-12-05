import { chatService, ActiveGeneration, ChatAttachment, ChatMode, ChatSendError, Conversation, HTTP_NOT_FOUND, Message, StreamEvent } from './api';
import { onSessionReset } from '../utils/sessionReset';
type ResearchStep = NonNullable<Message['research_trace']>[number];
export type RunStatus = 'streaming' | 'done' | 'failed' | 'stopped';
export interface ChatRun {
  key: string;
  originView: number;
  conversationId: number | null;
  title: string;
  startedAt: string;
  userMessage: Message | null;
  botMessage: Message;
  started: boolean;
  status: RunStatus;
}
export interface RunRequest {
  content: string;
  attachments: ChatAttachment[];
  conversationId: number | null;
  conversationTitle: string | null;
  connectionId: number;
  model: string;
  reasoningEffort: string;
  mode: ChatMode;
  allowWeb: boolean;
  retryMessageId: number | null;
}
export interface ThreadRefresh {
  conversationId: number;
  token: number;
}
export interface ChatSessionState {
  run: ChatRun | null;
  unread: ReadonlySet<number>;
  newViewToken: number;
  refresh: ThreadRefresh | null;
}
export interface ChatDraft {
  text: string;
  attachments: ChatAttachment[];
}
export type ChatActivity = 'generating' | 'waiting' | 'unread';
type FollowOutcome = RunStatus | 'gone' | 'lost' | 'detached';
const SEND_INTERRUPTED_MESSAGE = '連線中斷，訊息可能沒有送出，請重新傳送。';
const STREAM_ERROR_MESSAGE = '處理訊息時發生錯誤';
const RECONNECT_DELAYS_MS = [1000, 2000, 4000];
const ATTACHED_VIEW = -1;
export const NEW_DRAFT_KEY = 'new';
const EMPTY_DRAFT: ChatDraft = { text: '', attachments: [] };
const isAbortError = (err: unknown): boolean => {
  const name = (err as { name?: string } | null)?.name;
  return name === 'CanceledError' || name === 'AbortError';
};
const isNotFound = (err: unknown): boolean =>
  (err instanceof ChatSendError && err.status === HTTP_NOT_FOUND)
  || (err as { response?: { status?: number } } | null)?.response?.status === HTTP_NOT_FOUND;
const settleRunningSteps = (trace: ResearchStep[] | undefined): ResearchStep[] | undefined =>
  trace?.map((step) => (step.status === 'running' ? { ...step, status: 'interrupted' } : step));
const updateBot = (run: ChatRun, update: (message: Message) => Message): ChatRun => ({
  ...run,
  botMessage: update(run.botMessage),
});
const markStopped = (run: ChatRun): ChatRun =>
  updateBot(run, (m) => ({
    ...m,
    stopped: true,
    pending_approval: null,
    pending_question: null,
    research_trace: settleRunningSteps(m.research_trace),
  }));
const markDisconnected = (run: ChatRun): ChatRun =>
  updateBot(run, (m) => ({
    ...m,
    disconnected: true,
    pending_approval: null,
    pending_question: null,
  }));
const markSendInterrupted = (run: ChatRun): ChatRun =>
  updateBot(run, (m) => ({
    ...m,
    pending_approval: null,
    pending_question: null,
    error: SEND_INTERRUPTED_MESSAGE,
    research_trace: settleRunningSteps(m.research_trace),
  }));
const restartBot = (run: ChatRun): ChatRun => ({
  ...run,
  botMessage: {
    client_key: run.botMessage.client_key,
    content: '',
    is_user: false,
    created_at: run.botMessage.created_at,
    model_name: run.botMessage.model_name,
    reasoning_effort: run.botMessage.reasoning_effort,
    research_trace: [],
    sources: [],
    sources_detail: [],
  },
});
const terminalStatus = (ev: StreamEvent): RunStatus | null => {
  if (ev.event === 'done') return 'done';
  if (ev.event === 'error') return 'failed';
  if (ev.event === 'stopped') return 'stopped';
  return null;
};
export const applyStreamEvent = (run: ChatRun, ev: StreamEvent): ChatRun => {
  const data = ev.data;
  switch (ev.event) {
    case 'start': {
      const fileIds: Array<number | null> = Array.isArray(data?.attachment_file_ids) ? data.attachment_file_ids : [];
      const userMessage = run.userMessage && {
        ...run.userMessage,
        id: data?.user_message_id ?? run.userMessage.id,
        attachments: fileIds.some((fileId) => fileId !== null)
          ? (run.userMessage.attachments || []).map((att, index) => ({ ...att, file_id: fileIds[index] ?? null }))
          : run.userMessage.attachments,
      };
      return { ...run, started: true, conversationId: data?.conversation_id ?? run.conversationId, userMessage };
    }
    case 'step_start':
      return updateBot(run, (m) => {
        const trace = m.research_trace || [];
        if (trace.some((step) => step.step === data.step)) return m;
        return { ...m, research_trace: [...trace, { ...data, status: 'running' }] };
      });
    case 'step_end':
      return updateBot(run, (m) => {
        const trace = m.research_trace || [];
        const updated = trace.map((step) => (step.step === data.step ? { ...step, ...data } : step));
        if (!trace.some((step) => step.step === data.step)) updated.push(data);
        return { ...m, research_trace: updated };
      });
    case 'approval_required':
      return updateBot(run, (m) => ({ ...m, pending_approval: data }));
    case 'approval_resolved':
      return updateBot(run, (m) => (m.pending_approval?.approval_id === data?.approval_id ? { ...m, pending_approval: null } : m));
    case 'question':
      return updateBot(run, (m) => ({ ...m, pending_question: data }));
    case 'question_resolved':
      return updateBot(run, (m) => (m.pending_question?.question_id === data?.question_id ? { ...m, pending_question: null } : m));
    case 'plan':
      return updateBot(run, (m) => ({ ...m, plan: Array.isArray(data?.items) ? data.items : m.plan }));
    case 'file':
      return updateBot(run, (m) => ({ ...m, files: [...(m.files || []), data] }));
    case 'token':
      return updateBot(run, (m) => ({ ...m, content: (m.content || '') + (data?.content || '') }));
    case 'answer_reset':
      return updateBot(run, (m) => ({ ...m, content: data?.content || '' }));
    case 'sources':
      return updateBot(run, (m) => ({ ...m, sources: data?.sources || [], sources_detail: data?.sources_detail || [] }));
    case 'done':
      return {
        ...run,
        conversationId: data.conversation_id ?? run.conversationId,
        botMessage: {
          ...run.botMessage,
          id: data.message_id ?? run.botMessage.id,
          content: data.answer || run.botMessage.content,
          sources: data.sources || run.botMessage.sources,
          sources_detail: data.sources_detail || run.botMessage.sources_detail,
          research_trace: data.research_trace || run.botMessage.research_trace,
          plan: data.plan || run.botMessage.plan,
          files: data.files || run.botMessage.files,
          truncated: Boolean(data.truncated),
          incomplete: Boolean(data.incomplete),
          error_id: data.error_id ?? null,
        },
      };
    case 'error':
      return updateBot(run, (m) => ({
        ...m,
        pending_approval: null,
        pending_question: null,
        error: data?.detail || STREAM_ERROR_MESSAGE,
        research_trace: settleRunningSteps(m.research_trace),
      }));
    case 'stopped':
      return markStopped(run);
    default:
      return run;
  }
};
const runMessages = (run: ChatRun): Message[] => (run.userMessage ? [run.userMessage, run.botMessage] : [run.botMessage]);
const lastQuestionModel = (messages: Message[]): string | null | undefined => {
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    if (messages[index].is_user) return messages[index].model_name;
  }
  return undefined;
};
export const mergeRunMessages = (base: Message[], run: ChatRun | null): Message[] => {
  if (!run) return base;
  const added = runMessages(run);
  const savedIds = new Set(added.map((message) => message.id).filter((id): id is number => id !== undefined));
  const kept = savedIds.size > 0 ? base.filter((message) => message.id === undefined || !savedIds.has(message.id)) : base;
  const model = run.botMessage.model_name ? null : lastQuestionModel(kept);
  if (!model) return [...kept, ...added];
  return [...kept, ...added.map((message) => (message === run.botMessage ? { ...message, model_name: model } : message))];
};
export const savedRunMessageCount = (base: Message[], run: ChatRun | null): number => {
  if (!run) return 0;
  const baseIds = new Set(base.map((message) => message.id));
  return runMessages(run).filter((message) => message.id !== undefined && !baseIds.has(message.id)).length;
};
export const dropAfter = (messages: Message[], messageId: number): Message[] => {
  const index = messages.findIndex((message) => message.id === messageId);
  return index === -1 ? messages : messages.slice(0, index + 1);
};
export const withRunConversation = (conversations: Conversation[], run: ChatRun | null): Conversation[] => {
  if (!run || run.conversationId === null || run.status !== 'streaming') return conversations;
  const existing = conversations.find((conversation) => conversation.id === run.conversationId);
  const row: Conversation = existing
    ? { ...existing, updated_at: run.startedAt }
    : { id: run.conversationId, title: run.title, created_at: run.startedAt, updated_at: run.startedAt };
  return [row, ...conversations.filter((conversation) => conversation.id !== run.conversationId)];
};
export const isRunInView = (
  run: ChatRun | null,
  viewConversationId: number | null,
  newViewToken: number
): run is ChatRun => {
  if (!run) return false;
  if (viewConversationId !== null) return run.conversationId === viewConversationId;
  return run.originView === newViewToken;
};
export const chatActivity = (session: ChatSessionState): ChatActivity | null => {
  const run = session.run;
  if (run?.status === 'streaming') {
    return run.botMessage.pending_question || run.botMessage.pending_approval ? 'waiting' : 'generating';
  }
  return session.unread.size > 0 ? 'unread' : null;
};
const initialState = (): ChatSessionState => ({ run: null, unread: new Set(), newViewToken: 0, refresh: null });
let state: ChatSessionState = initialState();
let abortController: AbortController | null = null;
let viewedConversationId: number | null = null;
let runSequence = 0;
let sessionEpoch = 0;
let pendingStopKey: string | null = null;
let resumeQueue: Promise<unknown> = Promise.resolve();
const listeners = new Set<() => void>();
const drafts = new Map<string, ChatDraft>();
const draftListeners = new Set<() => void>();
const emit = (next: ChatSessionState) => {
  state = next;
  listeners.forEach((listener) => listener());
};
const emitDrafts = () => {
  draftListeners.forEach((listener) => listener());
};
const patchRun = (key: string, update: (run: ChatRun) => ChatRun) => {
  if (state.run?.key !== key) return;
  emit({ ...state, run: update(state.run) });
};
const nextRunKey = (): string => {
  runSequence += 1;
  return `run-${runSequence}`;
};
const withUnread = (conversationId: number | null): ReadonlySet<number> =>
  conversationId !== null && conversationId !== viewedConversationId ? new Set(state.unread).add(conversationId) : state.unread;
const settleRun = (key: string, status: RunStatus) => {
  const run = state.run;
  if (!run || run.key !== key) return;
  emit({
    ...state,
    run: { ...run, status },
    unread: status === 'stopped' ? state.unread : withUnread(run.conversationId),
  });
};
const dropRun = (key: string) => {
  const run = state.run;
  if (!run || run.key !== key) return;
  const conversationId = run.conversationId;
  emit({
    ...state,
    run: null,
    unread: withUnread(conversationId),
    refresh: conversationId === null ? state.refresh : { conversationId, token: (state.refresh?.token ?? 0) + 1 },
  });
};
export const getChatSession = (): ChatSessionState => state;
const isStreaming = (): boolean => getChatSession().run?.status === 'streaming';
const isFollowing = (conversationId: number): boolean => {
  const run = getChatSession().run;
  return run?.status === 'streaming' && run.conversationId === conversationId;
};
export const subscribeChatSession = (listener: () => void): (() => void) => {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
};
const pause = (ms: number, signal: AbortSignal): Promise<void> =>
  new Promise((resolve) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener('abort', () => {
      clearTimeout(timer);
      resolve();
    }, { once: true });
  });
const requestStop = async (conversationId: number): Promise<void> => {
  try {
    await chatService.stopGeneration(conversationId);
  } catch (err) {
    if (!isNotFound(err)) throw err;
  }
};
const flushPendingStop = (key: string) => {
  if (pendingStopKey !== key) return;
  pendingStopKey = null;
  const conversationId = state.run?.key === key ? state.run.conversationId : null;
  if (conversationId !== null) requestStop(conversationId).catch(() => undefined);
};
const followGeneration = async (key: string, conversationId: number, signal: AbortSignal): Promise<FollowOutcome> => {
  for (let attempt = 0; ; attempt += 1) {
    const result: { outcome: RunStatus | null } = { outcome: null };
    try {
      await chatService.followGeneration(conversationId, (ev) => {
        if (ev.event === 'start') patchRun(key, restartBot);
        result.outcome = terminalStatus(ev) ?? result.outcome;
        patchRun(key, (run) => applyStreamEvent(run, ev));
        if (ev.event === 'start') flushPendingStop(key);
      }, signal);
    } catch (err) {
      if (signal.aborted || isAbortError(err)) return 'detached';
      if (isNotFound(err)) return 'gone';
    }
    if (result.outcome !== null) return result.outcome;
    if (signal.aborted) return 'detached';
    if (attempt >= RECONNECT_DELAYS_MS.length) return 'lost';
    await pause(RECONNECT_DELAYS_MS[attempt], signal);
    if (signal.aborted) return 'detached';
  }
};
const finishRun = async (key: string, controller: AbortController, streamed: RunStatus | null): Promise<void> => {
  let outcome: FollowOutcome | null = streamed;
  if (outcome === null) {
    const run = state.run?.key === key ? state.run : null;
    if (!run) {
      outcome = 'detached';
    } else if (!run.started || run.conversationId === null) {
      patchRun(key, markSendInterrupted);
      outcome = 'failed';
    } else {
      outcome = await followGeneration(key, run.conversationId, controller.signal);
    }
  }
  if (abortController === controller) abortController = null;
  if (pendingStopKey === key) pendingStopKey = null;
  if (outcome === 'detached') return;
  if (outcome === 'gone') {
    dropRun(key);
    return;
  }
  if (outcome === 'lost') {
    patchRun(key, markDisconnected);
    settleRun(key, 'failed');
    return;
  }
  settleRun(key, outcome);
};
export const startRun = async (request: RunRequest): Promise<void> => {
  if (isStreaming()) return;
  const key = nextRunKey();
  const startedAt = new Date().toISOString();
  const controller = new AbortController();
  abortController = controller;
  emit({
    ...state,
    run: {
      key,
      originView: state.newViewToken,
      conversationId: request.conversationId,
      title: request.conversationTitle ?? request.content.trim(),
      startedAt,
      userMessage: request.retryMessageId === null
        ? { client_key: `${key}-user`, content: request.content, is_user: true, created_at: startedAt, attachments: request.attachments }
        : null,
      botMessage: {
        client_key: `${key}-assistant`,
        content: '',
        is_user: false,
        created_at: startedAt,
        model_name: request.model,
        reasoning_effort: request.reasoningEffort,
        research_trace: [],
        sources: [],
        sources_detail: [],
      },
      started: false,
      status: 'streaming',
    },
  });
  const result: { outcome: RunStatus | null } = { outcome: null };
  try {
    await chatService.sendMessageStream(
      request.content,
      request.conversationId,
      request.connectionId,
      request.model,
      request.reasoningEffort,
      request.mode,
      request.allowWeb,
      (ev) => {
        result.outcome = terminalStatus(ev) ?? result.outcome;
        patchRun(key, (run) => applyStreamEvent(run, ev));
        if (ev.event === 'start') flushPendingStop(key);
      },
      controller.signal,
      request.attachments,
      request.retryMessageId
    );
  } catch (err) {
    if (controller.signal.aborted || isAbortError(err)) {
      if (abortController === controller) abortController = null;
      return;
    }
    if (state.run?.key === key && !state.run.started) {
      if (abortController === controller) abortController = null;
      if (pendingStopKey === key) pendingStopKey = null;
      emit({ ...state, run: null });
      throw err;
    }
  }
  await finishRun(key, controller, result.outcome);
};
export const stopRun = async (): Promise<void> => {
  const run = state.run;
  if (!run || run.status !== 'streaming') return;
  if (!run.started || run.conversationId === null) {
    pendingStopKey = run.key;
    return;
  }
  await requestStop(run.conversationId);
};
const attachRun = (generation: ActiveGeneration): void => {
  const key = nextRunKey();
  const controller = new AbortController();
  abortController?.abort();
  abortController = controller;
  emit({
    ...state,
    run: {
      key,
      originView: ATTACHED_VIEW,
      conversationId: generation.conversation_id,
      title: generation.title,
      startedAt: generation.started_at,
      userMessage: null,
      botMessage: {
        client_key: `${key}-assistant`,
        content: '',
        is_user: false,
        created_at: generation.started_at,
        research_trace: [],
        sources: [],
        sources_detail: [],
      },
      started: true,
      status: 'streaming',
    },
  });
  void finishRun(key, controller, null);
};
const resume = (pick: (generations: ActiveGeneration[]) => ActiveGeneration | undefined): Promise<void> => {
  const attempt = resumeQueue.then(async () => {
    if (isStreaming()) return;
    const epoch = sessionEpoch;
    const generations = await chatService.listGenerations();
    if (epoch !== sessionEpoch || isStreaming()) return;
    const target = pick(generations);
    if (target) attachRun(target);
  });
  resumeQueue = attempt.catch(() => undefined);
  return attempt;
};
export const resumeConversation = async (conversationId: number): Promise<boolean> => {
  if (!isStreaming()) {
    await resume((generations) => generations.find((generation) => generation.conversation_id === conversationId));
  }
  return isFollowing(conversationId);
};
export const resumeAny = (preferredConversationId: number | null): Promise<void> =>
  resume((generations) =>
    generations.find((generation) => generation.conversation_id === preferredConversationId) ?? generations[0]
  );
export const reconnectRun = async (): Promise<void> => {
  const run = state.run;
  if (!run || !run.botMessage.disconnected || run.conversationId === null) return;
  const following = await resumeConversation(run.conversationId);
  if (!following) dropRun(run.key);
};
export const beginNewView = (): void => {
  emit({ ...state, newViewToken: state.newViewToken + 1 });
};
export const setViewedConversation = (conversationId: number | null): void => {
  viewedConversationId = conversationId;
  if (conversationId === null || !state.unread.has(conversationId)) return;
  const unread = new Set(state.unread);
  unread.delete(conversationId);
  emit({ ...state, unread });
};
export const forgetConversation = (conversationId: number): void => {
  const ownsRun = state.run?.conversationId === conversationId;
  if (ownsRun) abortController?.abort();
  if (ownsRun || state.unread.has(conversationId)) {
    const unread = new Set(state.unread);
    unread.delete(conversationId);
    emit({ ...state, run: ownsRun ? null : state.run, unread });
  }
  if (drafts.delete(draftKeyFor(conversationId))) emitDrafts();
};
export const draftKeyFor = (conversationId: number | null): string =>
  conversationId === null ? NEW_DRAFT_KEY : `c:${conversationId}`;
export const readDraft = (key: string): ChatDraft => drafts.get(key) ?? EMPTY_DRAFT;
export const writeDraft = (key: string, draft: ChatDraft): void => {
  if (!draft.text && draft.attachments.length === 0) {
    drafts.delete(key);
  } else {
    drafts.set(key, draft);
  }
  emitDrafts();
};
export const moveDraft = (from: string, to: string): void => {
  const draft = drafts.get(from);
  if (!draft || drafts.has(to)) return;
  drafts.delete(from);
  drafts.set(to, draft);
  emitDrafts();
};
export const subscribeDrafts = (listener: () => void): (() => void) => {
  draftListeners.add(listener);
  return () => {
    draftListeners.delete(listener);
  };
};
export const resetChatSession = (): void => {
  sessionEpoch += 1;
  abortController?.abort();
  abortController = null;
  pendingStopKey = null;
  viewedConversationId = null;
  drafts.clear();
  emit(initialState());
  emitDrafts();
};
onSessionReset(resetChatSession);
if (typeof window !== 'undefined') {
  window.addEventListener('online', () => {
    reconnectRun().catch(() => undefined);
  });
}
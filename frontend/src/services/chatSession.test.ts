import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ActiveGeneration, chatService, ChatSendError, Conversation, Message, StreamEvent } from './api';
import {
  applyStreamEvent,
  beginNewView,
  chatActivity,
  ChatRun,
  draftKeyFor,
  dropAfter,
  forgetConversation,
  getChatSession,
  isRunInView,
  mergeRunMessages,
  moveDraft,
  NEW_DRAFT_KEY,
  readDraft,
  reconnectRun,
  resetChatSession,
  resumeAny,
  resumeConversation,
  RunRequest,
  savedRunMessageCount,
  setViewedConversation,
  startRun,
  stopRun,
  subscribeChatSession,
  withRunConversation,
  writeDraft,
} from './chatSession';
const request = (overrides: Partial<RunRequest> = {}): RunRequest => ({
  content: '特休怎麼算',
  attachments: [],
  conversationId: null,
  conversationTitle: null,
  connectionId: 1,
  model: 'fake-slow',
  reasoningEffort: 'medium',
  mode: 'research',
  allowWeb: true,
  retryMessageId: null,
  ...overrides,
});
interface StreamControl {
  emit: (event: StreamEvent) => void;
  finish: () => void;
  fail: (err: unknown) => void;
}
const abortError = () => Object.assign(new Error('aborted'), { name: 'AbortError' });
const fakeStream = () => {
  const control: StreamControl = { emit: () => {}, finish: () => {}, fail: () => {} };
  const spy = vi.spyOn(chatService, 'sendMessageStream').mockImplementation(
    (_content, _conversationId, _connectionId, _model, _effort, _mode, _allowWeb, onEvent, signal) =>
      new Promise<void>((resolve, reject) => {
        control.emit = onEvent;
        control.finish = resolve;
        control.fail = reject;
        signal?.addEventListener('abort', () => reject(abortError()));
      })
  );
  return { spy, control };
};
const fakeFollow = () => {
  const control: StreamControl = { emit: () => {}, finish: () => {}, fail: () => {} };
  const spy = vi.spyOn(chatService, 'followGeneration').mockImplementation(
    (_conversationId, onEvent, signal) =>
      new Promise<void>((resolve, reject) => {
        control.emit = onEvent;
        control.finish = resolve;
        control.fail = reject;
        signal.addEventListener('abort', () => reject(abortError()));
      })
  );
  return { spy, control };
};
const generation = (overrides: Partial<ActiveGeneration> = {}): ActiveGeneration => ({
  conversation_id: 9,
  user_message_id: 31,
  title: '請假規定',
  started_at: '2026-12-05T08:00:00+00:00',
  waiting_for: null,
  ...overrides,
});
const noGeneration = () => new ChatSendError('這個對話目前沒有正在產生的回答', 404);
const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
const currentRun = (): ChatRun => {
  const run = getChatSession().run;
  if (!run) throw new Error('no run');
  return run;
};
const windowStub = { addEventListener: vi.fn(), removeEventListener: vi.fn() };
beforeEach(() => {
  windowStub.addEventListener.mockClear();
  windowStub.removeEventListener.mockClear();
  vi.stubGlobal('window', windowStub);
});
afterEach(() => {
  resetChatSession();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
describe('chat run', () => {
  it('lives outside any page and learns its conversation as soon as the stream starts', async () => {
    const { control } = fakeStream();
    const notified = vi.fn();
    const unsubscribe = subscribeChatSession(notified);
    const finished = startRun(request());
    expect(currentRun().status).toBe('streaming');
    expect(currentRun().conversationId).toBeNull();
    expect(currentRun().userMessage?.client_key).toBe(`${currentRun().key}-user`);
    control.emit({ event: 'start', data: { conversation_id: 9, user_message_id: 31, attachment_file_ids: [] } });
    expect(currentRun().conversationId).toBe(9);
    expect(currentRun().started).toBe(true);
    expect(currentRun().userMessage?.id).toBe(31);
    control.emit({ event: 'token', data: { content: '滿一年' } });
    control.emit({ event: 'token', data: { content: '七天' } });
    expect(currentRun().botMessage.content).toBe('滿一年七天');
    control.emit({ event: 'done', data: { message_id: 32, conversation_id: 9, answer: '滿一年七天。', truncated: true } });
    expect(currentRun().status).toBe('streaming');
    control.finish();
    await finished;
    expect(currentRun().status).toBe('done');
    expect(currentRun().botMessage).toMatchObject({ id: 32, content: '滿一年七天。', truncated: true, incomplete: false });
    expect(currentRun().botMessage.client_key).toBe(`${currentRun().key}-assistant`);
    expect(notified).toHaveBeenCalled();
    unsubscribe();
  });
  it('does not warn before the page unloads, because the answer keeps generating on the server', async () => {
    const { control } = fakeStream();
    const finished = startRun(request());
    expect(windowStub.addEventListener).not.toHaveBeenCalled();
    control.emit({ event: 'done', data: { message_id: 2 } });
    control.finish();
    await finished;
  });
  it('drops the run and rejects when the request fails before it starts', async () => {
    const { control } = fakeStream();
    const finished = startRun(request({ conversationId: 9 }));
    control.fail(new Error('這個對話正在產生回答，請等它完成或先停止'));
    await expect(finished).rejects.toThrow('這個對話正在產生回答');
    expect(getChatSession().run).toBeNull();
  });
  it('asks the server to stop and keeps the shown text once the server confirms', async () => {
    const { control } = fakeStream();
    const stop = vi.spyOn(chatService, 'stopGeneration').mockResolvedValue();
    const finished = startRun(request());
    control.emit({ event: 'start', data: { conversation_id: 9, user_message_id: 31 } });
    control.emit({ event: 'step_start', data: { step: 1, tool: 'search_knowledge_base' } });
    control.emit({ event: 'token', data: { content: '部分內容' } });
    await stopRun();
    expect(stop).toHaveBeenCalledWith(9);
    expect(currentRun().status).toBe('streaming');
    control.emit({ event: 'stopped', data: { conversation_id: 9 } });
    control.finish();
    await finished;
    expect(currentRun().status).toBe('stopped');
    expect(currentRun().botMessage).toMatchObject({ stopped: true, content: '部分內容' });
    expect(currentRun().botMessage.research_trace?.[0].status).toBe('interrupted');
    expect(getChatSession().unread.size).toBe(0);
  });
  it('waits for the conversation id before asking the server to stop', async () => {
    const { control } = fakeStream();
    const stop = vi.spyOn(chatService, 'stopGeneration').mockResolvedValue();
    const finished = startRun(request());
    await stopRun();
    expect(stop).not.toHaveBeenCalled();
    control.emit({ event: 'start', data: { conversation_id: 9, user_message_id: 31 } });
    expect(stop).toHaveBeenCalledWith(9);
    control.emit({ event: 'stopped', data: { conversation_id: 9 } });
    control.finish();
    await finished;
    expect(currentRun().status).toBe('stopped');
  });
  it('treats a stop that finds nothing left to stop as done and reports other failures', async () => {
    const { control } = fakeStream();
    const stop = vi.spyOn(chatService, 'stopGeneration').mockRejectedValueOnce({ response: { status: 404 } });
    const finished = startRun(request());
    control.emit({ event: 'start', data: { conversation_id: 9, user_message_id: 31 } });
    await expect(stopRun()).resolves.toBeUndefined();
    stop.mockRejectedValueOnce(new Error('Network Error'));
    await expect(stopRun()).rejects.toThrow('Network Error');
    control.emit({ event: 'done', data: { message_id: 32 } });
    control.finish();
    await finished;
  });
  it('follows the answer again when the connection drops', async () => {
    const { control } = fakeStream();
    const follow = fakeFollow();
    const finished = startRun(request());
    control.emit({ event: 'start', data: { conversation_id: 9, user_message_id: 31 } });
    control.emit({ event: 'token', data: { content: '滿一' } });
    control.fail(new TypeError('network error'));
    await settle();
    expect(follow.spy).toHaveBeenCalledWith(9, expect.any(Function), expect.anything());
    expect(currentRun().status).toBe('streaming');
    expect(currentRun().botMessage.content).toBe('滿一');
    follow.control.emit({ event: 'start', data: { conversation_id: 9, user_message_id: 31, attachment_file_ids: [] } });
    expect(currentRun().botMessage.content).toBe('');
    follow.control.emit({ event: 'token', data: { content: '滿一年七天' } });
    follow.control.emit({ event: 'done', data: { message_id: 32, conversation_id: 9, answer: '滿一年七天。' } });
    follow.control.finish();
    await finished;
    expect(currentRun().status).toBe('done');
    expect(currentRun().userMessage?.id).toBe(31);
    expect(currentRun().botMessage).toMatchObject({ id: 32, content: '滿一年七天。', model_name: 'fake-slow' });
  });
  it('reloads the thread when the answer ended while disconnected', async () => {
    const { control } = fakeStream();
    const follow = fakeFollow();
    setViewedConversation(4);
    const finished = startRun(request({ conversationId: 9 }));
    control.emit({ event: 'start', data: { conversation_id: 9, user_message_id: 31 } });
    control.finish();
    await settle();
    follow.control.fail(noGeneration());
    await finished;
    expect(getChatSession().run).toBeNull();
    expect(getChatSession().refresh).toEqual({ conversationId: 9, token: 1 });
    expect([...getChatSession().unread]).toEqual([9]);
  });
  it('gives up after repeated failures and marks the answer disconnected', async () => {
    vi.useFakeTimers();
    const { control } = fakeStream();
    const follow = vi.spyOn(chatService, 'followGeneration').mockRejectedValue(new TypeError('offline'));
    const finished = startRun(request());
    control.emit({ event: 'start', data: { conversation_id: 9, user_message_id: 31 } });
    control.emit({ event: 'step_start', data: { step: 1, tool: 'web_search' } });
    control.emit({ event: 'token', data: { content: '部分' } });
    control.finish();
    await vi.runAllTimersAsync();
    await finished;
    expect(follow).toHaveBeenCalledTimes(4);
    expect(currentRun().status).toBe('failed');
    expect(currentRun().botMessage).toMatchObject({ disconnected: true, content: '部分' });
    expect(currentRun().botMessage.error).toBeUndefined();
  });
  it('reports an interrupted send when the stream ends before the message is stored', async () => {
    const { control } = fakeStream();
    const follow = fakeFollow();
    const finished = startRun(request());
    control.finish();
    await finished;
    expect(follow.spy).not.toHaveBeenCalled();
    expect(currentRun().status).toBe('failed');
    expect(currentRun().botMessage.error).toBe('連線中斷，訊息可能沒有送出，請重新傳送。');
  });
  it('shows the server error and clears a waiting question', async () => {
    const { control } = fakeStream();
    const finished = startRun(request());
    control.emit({ event: 'start', data: { conversation_id: 9, user_message_id: 31 } });
    control.emit({ event: 'question', data: { question_id: 'q1', step: 1, question: '哪一年？', options: [] } });
    control.emit({ event: 'error', data: { detail: '模型連線中斷，這次沒有產生回答。' } });
    control.finish();
    await finished;
    expect(currentRun().status).toBe('failed');
    expect(currentRun().botMessage).toMatchObject({ error: '模型連線中斷，這次沒有產生回答。', pending_question: null });
  });
  it('marks the conversation unread when it finishes while another one is on screen', async () => {
    const { control } = fakeStream();
    setViewedConversation(4);
    const finished = startRun(request({ conversationId: 9 }));
    control.emit({ event: 'start', data: { conversation_id: 9, user_message_id: 31 } });
    control.emit({ event: 'done', data: { message_id: 32 } });
    control.finish();
    await finished;
    expect([...getChatSession().unread]).toEqual([9]);
    expect(chatActivity(getChatSession())).toBe('unread');
    setViewedConversation(9);
    expect(getChatSession().unread.size).toBe(0);
    expect(chatActivity(getChatSession())).toBeNull();
  });
  it('does not mark the conversation unread when it is on screen', async () => {
    const { control } = fakeStream();
    setViewedConversation(9);
    const finished = startRun(request({ conversationId: 9 }));
    control.emit({ event: 'start', data: { conversation_id: 9, user_message_id: 31 } });
    control.emit({ event: 'done', data: { message_id: 32 } });
    control.finish();
    await finished;
    expect(getChatSession().unread.size).toBe(0);
  });
  it('allows one answer at a time', async () => {
    const { spy, control } = fakeStream();
    const finished = startRun(request());
    await startRun(request({ content: '第二個問題' }));
    expect(spy).toHaveBeenCalledTimes(1);
    expect(currentRun().userMessage?.content).toBe('特休怎麼算');
    control.emit({ event: 'done', data: { message_id: 2 } });
    control.finish();
    await finished;
  });
  it('answers an existing question without adding it again', async () => {
    const { spy, control } = fakeStream();
    const finished = startRun(request({ conversationId: 9, conversationTitle: '請假規定', retryMessageId: 31 }));
    expect(currentRun().userMessage).toBeNull();
    expect(currentRun().title).toBe('請假規定');
    expect(spy.mock.calls[0][10]).toBe(31);
    control.emit({ event: 'start', data: { conversation_id: 9, user_message_id: 31 } });
    control.emit({ event: 'done', data: { message_id: 40, answer: '七天' } });
    control.finish();
    await finished;
    expect(mergeRunMessages([{ id: 31, content: '特休怎麼算', is_user: true }], currentRun()).map((m) => m.id)).toEqual([31, 40]);
  });
  it('forgets the run when its conversation is deleted and leaves stopping to the server', async () => {
    const { control } = fakeStream();
    const stop = vi.spyOn(chatService, 'stopGeneration').mockResolvedValue();
    const finished = startRun(request({ conversationId: 9 }));
    control.emit({ event: 'start', data: { conversation_id: 9, user_message_id: 31 } });
    writeDraft(draftKeyFor(9), { text: '下一題', attachments: [] });
    forgetConversation(9);
    expect(getChatSession().run).toBeNull();
    expect(readDraft(draftKeyFor(9)).text).toBe('');
    await finished;
    expect(getChatSession().run).toBeNull();
    expect(stop).not.toHaveBeenCalled();
  });
  it('clears everything when the session is reset', async () => {
    fakeStream();
    const finished = startRun(request({ conversationId: 9 }));
    writeDraft(NEW_DRAFT_KEY, { text: '草稿', attachments: [] });
    resetChatSession();
    await finished;
    expect(getChatSession()).toMatchObject({ run: null, newViewToken: 0, refresh: null });
    expect(readDraft(NEW_DRAFT_KEY).text).toBe('');
  });
});
describe('answers still generating on the server', () => {
  it('picks up the open conversation after a reload and replays what was produced', async () => {
    vi.spyOn(chatService, 'listGenerations').mockResolvedValue([generation({ conversation_id: 4, title: '報帳' }), generation()]);
    const follow = fakeFollow();
    await resumeAny(9);
    expect(currentRun()).toMatchObject({ conversationId: 9, title: '請假規定', status: 'streaming', started: true, userMessage: null });
    expect(follow.spy).toHaveBeenCalledWith(9, expect.any(Function), expect.anything());
    expect(isRunInView(currentRun(), 9, getChatSession().newViewToken)).toBe(true);
    expect(isRunInView(currentRun(), null, getChatSession().newViewToken)).toBe(false);
    expect(chatActivity(getChatSession())).toBe('generating');
    follow.control.emit({ event: 'start', data: { conversation_id: 9, user_message_id: 31, attachment_file_ids: [] } });
    follow.control.emit({ event: 'token', data: { content: '滿一年' } });
    follow.control.emit({ event: 'question', data: { question_id: 'q1', step: 1, question: '哪一年？', options: [] } });
    expect(chatActivity(getChatSession())).toBe('waiting');
    follow.control.emit({ event: 'question_resolved', data: { question_id: 'q1', answered: true } });
    follow.control.emit({ event: 'done', data: { message_id: 32, conversation_id: 9, answer: '滿一年七天。' } });
    follow.control.finish();
    await settle();
    expect(currentRun().status).toBe('done');
    expect(mergeRunMessages([{ id: 31, content: '特休怎麼算', is_user: true }], currentRun()).map((m) => m.id)).toEqual([31, 32]);
  });
  it('picks up the newest one when the open conversation is not generating', async () => {
    vi.spyOn(chatService, 'listGenerations').mockResolvedValue([generation({ conversation_id: 4, title: '報帳' }), generation()]);
    fakeFollow();
    await resumeAny(null);
    expect(currentRun()).toMatchObject({ conversationId: 4, title: '報帳' });
  });
  it('tells whether a conversation is being followed', async () => {
    const list = vi.spyOn(chatService, 'listGenerations').mockResolvedValue([]);
    fakeFollow();
    expect(await resumeConversation(9)).toBe(false);
    expect(getChatSession().run).toBeNull();
    list.mockResolvedValue([generation({ conversation_id: 4 }), generation()]);
    expect(await resumeConversation(9)).toBe(true);
    expect(currentRun().conversationId).toBe(9);
    list.mockClear();
    expect(await resumeConversation(4)).toBe(false);
    expect(await resumeConversation(9)).toBe(true);
    expect(list).not.toHaveBeenCalled();
  });
  it('does not attach an answer for a session that was reset meanwhile', async () => {
    const pending: { resolve: (generations: ActiveGeneration[]) => void } = { resolve: () => {} };
    vi.spyOn(chatService, 'listGenerations').mockImplementation(() => new Promise((resolve) => {
      pending.resolve = resolve;
    }));
    const follow = fakeFollow();
    const resumed = resumeAny(null);
    await settle();
    resetChatSession();
    pending.resolve([generation()]);
    await resumed;
    expect(getChatSession().run).toBeNull();
    expect(follow.spy).not.toHaveBeenCalled();
  });
  it('reconnects a disconnected answer, or reloads the thread when it is over', async () => {
    vi.useFakeTimers();
    const { control } = fakeStream();
    const follow = vi.spyOn(chatService, 'followGeneration').mockRejectedValue(new TypeError('offline'));
    const finished = startRun(request({ conversationId: 9 }));
    control.emit({ event: 'start', data: { conversation_id: 9, user_message_id: 31 } });
    control.finish();
    await vi.runAllTimersAsync();
    await finished;
    vi.useRealTimers();
    expect(currentRun().botMessage.disconnected).toBe(true);
    const list = vi.spyOn(chatService, 'listGenerations').mockResolvedValue([generation()]);
    follow.mockImplementation(() => new Promise<void>(() => {}));
    await reconnectRun();
    expect(currentRun()).toMatchObject({ status: 'streaming', conversationId: 9 });
    expect(currentRun().botMessage.disconnected).toBeUndefined();
    resetChatSession();
    await reconnectRun();
    expect(list).toHaveBeenCalledTimes(1);
  });
  it('drops a disconnected answer whose generation is over', async () => {
    vi.useFakeTimers();
    const { control } = fakeStream();
    vi.spyOn(chatService, 'followGeneration').mockRejectedValue(new TypeError('offline'));
    setViewedConversation(9);
    const finished = startRun(request({ conversationId: 9 }));
    control.emit({ event: 'start', data: { conversation_id: 9, user_message_id: 31 } });
    control.finish();
    await vi.runAllTimersAsync();
    await finished;
    vi.useRealTimers();
    vi.spyOn(chatService, 'listGenerations').mockResolvedValue([]);
    await reconnectRun();
    expect(getChatSession().run).toBeNull();
    expect(getChatSession().refresh).toEqual({ conversationId: 9, token: 1 });
    expect(getChatSession().unread.size).toBe(0);
  });
});
describe('run and thread', () => {
  const run = (overrides: Partial<ChatRun> = {}): ChatRun => ({
    key: 'run-1',
    originView: 0,
    conversationId: 9,
    title: '特休怎麼算',
    startedAt: '2026-12-05T08:00:00.000Z',
    userMessage: { client_key: 'run-1-user', id: 31, content: '特休怎麼算', is_user: true },
    botMessage: { client_key: 'run-1-assistant', content: '滿一年', is_user: false },
    started: true,
    status: 'streaming',
    ...overrides,
  });
  const saved = (id: number, isUser: boolean): Message => ({ id, content: `m${id}`, is_user: isUser });
  it('shows the run once when the server already returned its question', () => {
    const merged = mergeRunMessages([saved(29, true), saved(30, false), saved(31, true)], run());
    expect(merged.map((m) => m.client_key ?? m.id)).toEqual([29, 30, 'run-1-user', 'run-1-assistant']);
    expect(mergeRunMessages([saved(29, true)], null)).toHaveLength(1);
  });
  it('labels a re-followed answer with the model its question was asked with', () => {
    const question: Message = { ...saved(31, true), model_name: 'model-a' };
    const followed = run({ userMessage: null });
    expect(mergeRunMessages([saved(29, true), question], followed).at(-1)?.model_name).toBe('model-a');
    const own = run({ userMessage: null, botMessage: { client_key: 'run-1-assistant', content: '', is_user: false, model_name: 'model-b' } });
    expect(mergeRunMessages([question], own).at(-1)).toBe(own.botMessage);
  });
  it('counts only the saved run messages the thread does not hold yet', () => {
    expect(savedRunMessageCount([saved(29, true)], run())).toBe(1);
    expect(savedRunMessageCount([saved(31, true)], run())).toBe(0);
    const done = run({ botMessage: { client_key: 'run-1-assistant', id: 32, content: '七天', is_user: false } });
    expect(savedRunMessageCount([saved(29, true)], done)).toBe(2);
  });
  it('drops everything after the question being answered again', () => {
    const stopped: Message = { content: '部分', is_user: false, stopped: true };
    const incomplete: Message = { id: 32, content: '半', is_user: false, incomplete: true };
    const messages = [saved(29, true), saved(31, true), incomplete, stopped];
    expect(dropAfter(messages, 31)).toEqual([saved(29, true), saved(31, true)]);
    expect(dropAfter(messages, 99)).toBe(messages);
  });
  it('lists a new conversation at once and moves the generating one to the top', () => {
    const listed: Conversation[] = [
      { id: 4, title: '報帳', created_at: '2026-12-01T00:00:00', updated_at: '2026-12-04T00:00:00' },
      { id: 9, title: '請假規定', created_at: '2026-12-01T00:00:00', updated_at: '2026-12-02T00:00:00' },
    ];
    expect(withRunConversation(listed, run()).map((c) => c.id)).toEqual([9, 4]);
    expect(withRunConversation(listed, run()).find((c) => c.id === 9)?.title).toBe('請假規定');
    expect(withRunConversation([listed[0]], run())[0]).toMatchObject({ id: 9, title: '特休怎麼算' });
    expect(withRunConversation(listed, run({ status: 'done' }))).toBe(listed);
    expect(withRunConversation(listed, run({ conversationId: null }))).toBe(listed);
  });
  it('knows which view a run belongs to', () => {
    expect(isRunInView(run(), 9, 0)).toBe(true);
    expect(isRunInView(run(), 4, 0)).toBe(false);
    expect(isRunInView(run({ conversationId: null }), null, 0)).toBe(true);
    expect(isRunInView(run(), null, 0)).toBe(true);
    expect(isRunInView(run(), null, 1)).toBe(false);
    expect(isRunInView(null, null, 0)).toBe(false);
  });
  it('applies stream events without touching the earlier state', () => {
    const before = run();
    const withStep = applyStreamEvent(before, { event: 'step_start', data: { step: 1, tool: 'web_search' } });
    const withResult = applyStreamEvent(withStep, { event: 'step_end', data: { step: 1, tool: 'web_search', status: 'success' } });
    const reset = applyStreamEvent(withResult, { event: 'answer_reset', data: {} });
    expect(before.botMessage.research_trace).toBeUndefined();
    expect(withStep.botMessage.research_trace?.[0].status).toBe('running');
    expect(withResult.botMessage.research_trace?.[0].status).toBe('success');
    expect(reset.botMessage.content).toBe('');
    const attached = applyStreamEvent(
      run({ started: false, userMessage: { client_key: 'run-1-user', content: '看這份', is_user: true, attachments: [{ filename: 'a.pdf', file_type: 'application/pdf' }] } }),
      { event: 'start', data: { conversation_id: 9, user_message_id: 31, attachment_file_ids: [7] } }
    );
    expect(attached.userMessage?.attachments?.[0].file_id).toBe(7);
  });
  it('keeps the partial answer of a model failure and marks it incomplete', () => {
    const done = applyStreamEvent(run(), { event: 'done', data: { message_id: 32, answer: '滿一年', incomplete: true, error_id: 'E-7' } });
    expect(done.botMessage).toMatchObject({ id: 32, content: '滿一年', incomplete: true, error_id: 'E-7', truncated: false });
    const stopped = applyStreamEvent(withRunningStep(run()), { event: 'stopped', data: { conversation_id: 9 } });
    expect(stopped.botMessage).toMatchObject({ stopped: true, content: '滿一年' });
    expect(stopped.botMessage.research_trace?.[0].status).toBe('interrupted');
  });
});
const withRunningStep = (run: ChatRun): ChatRun =>
  applyStreamEvent(run, { event: 'step_start', data: { step: 1, tool: 'web_search' } });
describe('drafts and views', () => {
  it('keeps a draft per conversation and moves it when a new conversation gets its id', () => {
    writeDraft(NEW_DRAFT_KEY, { text: '還沒問完', attachments: [] });
    writeDraft(draftKeyFor(4), { text: '報帳的追問', attachments: [] });
    expect(readDraft(draftKeyFor(4)).text).toBe('報帳的追問');
    moveDraft(NEW_DRAFT_KEY, draftKeyFor(9));
    expect(readDraft(NEW_DRAFT_KEY).text).toBe('');
    expect(readDraft(draftKeyFor(9)).text).toBe('還沒問完');
    moveDraft(draftKeyFor(9), draftKeyFor(4));
    expect(readDraft(draftKeyFor(4)).text).toBe('報帳的追問');
    writeDraft(draftKeyFor(9), { text: '', attachments: [] });
    expect(readDraft(draftKeyFor(9))).toBe(readDraft('never-written'));
  });
  it('separates a fresh new conversation from the one a run started in', () => {
    fakeStream();
    startRun(request()).catch(() => {});
    const origin = currentRun().originView;
    expect(isRunInView(currentRun(), null, getChatSession().newViewToken)).toBe(true);
    beginNewView();
    expect(getChatSession().newViewToken).toBe(origin + 1);
    expect(isRunInView(currentRun(), null, getChatSession().newViewToken)).toBe(false);
  });
});
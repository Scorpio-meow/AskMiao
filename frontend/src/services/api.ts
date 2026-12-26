import axios, { AxiosInstance, InternalAxiosRequestConfig, AxiosResponse } from 'axios';
import { isTokenExpired, clearAuth, isSignedOutPage, storedTokenOwner, tokenOwner } from '../utils/tokenUtils.ts';
import { currentSession, onSessionReset } from '../utils/sessionReset.ts';
import { describeRequestError, devWarn } from '../utils/secureLogger.ts';
import { createSseParser, parseSseData } from './sse.ts';
export interface ChatAttachment {
  id?: string;
  filename: string;
  file_type: string;
  file_size?: number;
  data_url?: string;
  content?: string;
  file_id?: number | null;
  file?: File;
}
export interface ConversationFile {
  id: number;
  filename: string;
  media_type: string;
  size_bytes: number;
  origin: 'user' | 'assistant';
  version: number;
  parent_id: number | null;
  created_at: string | null;
}
export interface PreviewRun {
  text: string;
  bold: boolean;
  italic: boolean;
}
export interface PreviewTable {
  type: 'table';
  rows: string[][];
  truncated: boolean;
}
export type PreviewBlock =
  | { type: 'heading'; level: number; runs: PreviewRun[] }
  | { type: 'paragraph'; runs: PreviewRun[] }
  | { type: 'list_item'; ordered: boolean; level: number; runs: PreviewRun[] }
  | PreviewTable;
export interface PreviewSheet {
  name: string;
  rows: string[][];
  truncated: boolean;
}
export interface PreviewSlide {
  number: number;
  title: string;
  notes: string;
  images: number;
  items: Array<{ type: 'text'; level: number; text: string } | PreviewTable>;
}
export type FilePreview =
  | { type: 'pages'; page_count: number }
  | { type: 'document'; blocks: PreviewBlock[]; truncated: boolean }
  | { type: 'sheets'; sheets: PreviewSheet[]; truncated: boolean }
  | { type: 'slides'; slides: PreviewSlide[]; truncated: boolean }
  | { type: 'markdown' | 'text'; text: string; truncated: boolean; notice?: string }
  | { type: 'html'; text: string; truncated: boolean; outside_hosts: string[] }
  | { type: 'unsupported'; reason: string };
export interface PreviewSource {
  filename: string;
  load: () => Promise<FilePreview>;
  page: (pageNumber: number, signal: AbortSignal) => Promise<Blob>;
  viewUrl?: (runScripts: boolean) => Promise<string>;
}
export interface ConversationFileEvent {
  action: 'created' | 'updated' | 'deleted';
  file: ConversationFile;
}
export type ChatMode = 'research' | 'agent';
export interface PlanItem {
  step: string;
  status: 'pending' | 'in_progress' | 'completed';
}
export interface Message {
  id?: number;
  client_key?: string;
  content: string;
  is_user: boolean;
  created_at?: string;
  model_name?: string | null;
  reasoning_effort?: string | null;
  attachments?: ChatAttachment[];
  sources?: string[];
  sources_detail?: Array<{
    source: string;
    chunk?: number;
    page?: number;
    score?: number | null;
    snippet?: string;
    url?: string;
    citation?: number;
  }>;
  research_trace?: Array<{
    step: number;
    tool: string;
    arguments?: unknown;
    output_preview?: unknown;
    duration_seconds?: number;
    status?: string;
    note?: string;
    agent?: string;
  }>;
  think?: string | null;
  role?: string;
  isUser?: boolean;
  error?: string;
  stopped?: boolean;
  disconnected?: boolean;
  truncated?: boolean;
  incomplete?: boolean;
  error_id?: string | null;
  deleted_file_ids?: number[];
  pending_approval?: PendingToolApproval | null;
  pending_question?: PendingQuestion | null;
  plan?: PlanItem[] | null;
  files?: ConversationFileEvent[];
}
export interface PendingQuestion {
  question_id: string;
  step: number;
  question: string;
  options: string[];
}
export interface PendingToolApproval {
  approval_id: string;
  step: number;
  tool: string;
  kind: 'mcp' | 'skill_script' | 'custom_api' | 'file' | 'web_link';
  tool_display_name: string;
  target: string;
  arguments?: unknown;
}
export interface Conversation {
  id: number;
  title: string;
  created_at: string;
  updated_at: string;
  messages?: Message[];
}
export interface User {
  id: number;
  username: string;
  email: string;
  is_active: boolean;
  is_admin: boolean;
  role: string;
  email_verified?: boolean | null;
  created_at?: string;
  last_login?: string | null;
}
export interface UserConnectionAccess {
  personal: ChatConnectionOption[];
  shared: Array<ChatConnectionOption & { all_users: boolean; allowed: boolean }>;
}
const RAW_API_URL = (import.meta.env.VITE_API_BASE as string) || (import.meta.env.VITE_API_URL as string) || '/api';
const ensureTrailingApi = (urlString: string): string => {
  const trimmed = urlString.replace(/\/+$/, '');
  return trimmed.endsWith('/api') ? trimmed : `${trimmed}/api`;
};
const normalizeAbsoluteUrl = (rawUrl: string): string => {
  try {
    const parsed = new URL(rawUrl);
    if (parsed.hostname.includes('devtunnels.ms') && parsed.port) {
      devWarn('[api] Dropping explicit port from DevTunnels URL to avoid double port issues.', parsed.href);
      parsed.port = '';
    }
    const normalizedPath = ensureTrailingApi(parsed.pathname || '/api');
    parsed.pathname = normalizedPath;
    return parsed.toString().replace(/\/+$/, '');
  } catch (error) {
    devWarn('[api] Failed to parse API base URL, falling back to string normalization.', error);
    return ensureTrailingApi(rawUrl);
  }
};
const API_BASE_URL = RAW_API_URL.startsWith('http://') || RAW_API_URL.startsWith('https://')
  ? normalizeAbsoluteUrl(RAW_API_URL)
  : ensureTrailingApi(RAW_API_URL);
const api: AxiosInstance = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  withCredentials: true,
});
declare module 'axios' {
  interface AxiosRequestConfig {
    _retry?: boolean;
    _session?: number;
  }
}
const LOGOUT_TIMEOUT_MS = 10_000;
const OTHER_TAB_CHECKS = 5;
const OTHER_TAB_CHECK_INTERVAL_MS = 200;
export const LOGOUT_UNCONFIRMED_PARAM = 'logout_unconfirmed';
const LOGOUT_UNCONFIRMED_URL = `/login?${LOGOUT_UNCONFIRMED_PARAM}=1`;
export class SessionEndedError extends Error {
  constructor() {
    super('登入狀態已變更，請重新登入');
  }
}
const revokeSession = async (accessToken: string): Promise<boolean> => {
  try {
    const response = await fetch(`${API_BASE_URL}/auth/logout`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${accessToken}` },
      credentials: 'include',
      keepalive: true,
      signal: AbortSignal.timeout(LOGOUT_TIMEOUT_MS),
    });
    return response.ok;
  } catch (error) {
    console.error('登出請求失敗:', describeRequestError(error));
    return false;
  }
};
let endedSession: Promise<boolean> | null = null;
onSessionReset(() => {
  endedSession = null;
});
export const endSession = (): Promise<boolean> => {
  if (endedSession) return endedSession;
  const token = localStorage.getItem('access_token');
  clearAuth();
  endedSession = token === null ? Promise.resolve(true) : revokeSession(token);
  return endedSession;
};
const isRejected = (error: any): boolean => error?.response?.status === 401;
const tokenFromOtherTab = async (previous: string): Promise<string | null> => {
  for (let check = 0; check < OTHER_TAB_CHECKS; check++) {
    const token = localStorage.getItem('access_token');
    if (token !== previous) return token !== null && tokenOwner(token) === tokenOwner(previous) ? token : null;
    await new Promise((resolve) => setTimeout(resolve, OTHER_TAB_CHECK_INTERVAL_MS));
  }
  return null;
};
const requestAccessToken = async (): Promise<string> => {
  const session = currentSession();
  const previous = localStorage.getItem('access_token');
  const owner = tokenOwner(previous);
  if (previous === null) throw new SessionEndedError();
  let token: string;
  try {
    const response = await axios.post<{ access_token: string }>(`${API_BASE_URL}/auth/refresh`, {}, { withCredentials: true });
    token = response.data.access_token;
  } catch (error) {
    const replaced = isRejected(error) ? await tokenFromOtherTab(previous) : null;
    if (session !== currentSession()) throw new SessionEndedError();
    if (replaced === null) throw error;
    return replaced;
  }
  if (session !== currentSession() || owner === null || storedTokenOwner() !== owner || tokenOwner(token) !== owner) throw new SessionEndedError();
  localStorage.setItem('access_token', token);
  return token;
};
let refreshPromise: Promise<string> | null = null;
onSessionReset(() => {
  refreshPromise = null;
});
const refreshAccessToken = (): Promise<string> => {
  if (refreshPromise) return refreshPromise;
  const pending = requestAccessToken().finally(() => {
    if (refreshPromise === pending) refreshPromise = null;
  });
  refreshPromise = pending;
  return pending;
};
const signOut = async (): Promise<void> => {
  if (endedSession) return;
  const confirmed = await endSession();
  if (!isSignedOutPage()) window.location.replace(confirmed ? '/login' : LOGOUT_UNCONFIRMED_URL);
};
const refreshOrSignOut = async (): Promise<string> => {
  const session = currentSession();
  try {
    return await refreshAccessToken();
  } catch (error) {
    console.warn('[Token] Token 重新整理失敗:', describeRequestError(error));
    if (session === currentSession() && (isRejected(error) || error instanceof SessionEndedError)) await signOut();
    throw error;
  }
};
const currentAccessToken = async (): Promise<string | null> => {
  const token = localStorage.getItem('access_token');
  if (!token || !isTokenExpired(token, 300)) return token;
  try {
    return await refreshOrSignOut();
  } catch (error) {
    if (error instanceof SessionEndedError || isRejected(error)) throw error;
    return token;
  }
};
api.interceptors.request.use(
  async (config: InternalAxiosRequestConfig) => {
    if (isAuthPathWithoutRefresh(config.url)) return config;
    config._session ??= currentSession();
    const token = await currentAccessToken();
    if (config._session !== currentSession()) throw new SessionEndedError();
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => {
    return Promise.reject(error);
  }
);
const AUTH_PATHS_WITHOUT_REFRESH = ['/auth/login', '/auth/register', '/auth/register/email', '/auth/register/complete', '/auth/refresh'];
const isAuthPathWithoutRefresh = (url?: string): boolean => {
  if (!url) return false;
  const path = url.split('?')[0];
  return AUTH_PATHS_WITHOUT_REFRESH.some((authPath) => path.endsWith(authPath));
};
const isFromEndedSession = (config?: InternalAxiosRequestConfig): boolean =>
  config?._session !== undefined && config._session !== currentSession();
api.interceptors.response.use(
  (response: AxiosResponse) => {
    if (isFromEndedSession(response.config)) throw new SessionEndedError();
    return response;
  },
  async (error) => {
    const originalRequest = error.config;
    if (isFromEndedSession(originalRequest)) throw new SessionEndedError();
    if (error.response?.status === 401 && !originalRequest._retry && !isAuthPathWithoutRefresh(originalRequest.url)) {
      originalRequest._retry = true;
      const accessToken = await refreshOrSignOut();
      originalRequest.headers.Authorization = `Bearer ${accessToken}`;
      return api(originalRequest);
    }
    return Promise.reject(error);
  }
);
export interface StreamEvent {
  event: 'start' | 'step_start' | 'step_end' | 'approval_required' | 'approval_resolved' | 'question' | 'question_resolved' | 'plan' | 'file' | 'token' | 'answer_reset' | 'think' | 'sources' | 'done' | 'error' | 'stopped';
  data: any;
}
export interface ChatConnectionOption {
  id: number;
  name: string;
  provider: string;
  scope: 'personal' | 'shared';
  models: string[];
  omit_reasoning_effort: boolean;
}
export interface ChatOptions {
  connections: ChatConnectionOption[];
  web_search_enabled: boolean;
}
export const HTTP_CONFLICT = 409;
export class ChatSendError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}
export const HTTP_NOT_FOUND = 404;
export interface ActiveGeneration {
  conversation_id: number;
  user_message_id: number;
  title: string;
  started_at: string;
  waiting_for: 'question' | 'approval' | null;
}
const readEventStream = async (
  request: (token: string | null) => Promise<Response>,
  onEvent: (event: StreamEvent) => void
): Promise<void> => {
  const session = currentSession();
  let response = await request(await currentAccessToken());
  if (session !== currentSession()) throw new SessionEndedError();
  if (response.status === 401) {
    response = await request(await refreshOrSignOut());
  }
  if (!response.ok) {
    const errText = await response.text();
    let detail = errText;
    try {
      const parsed = JSON.parse(errText);
      detail = Array.isArray(parsed.detail)
        ? parsed.detail.map((item: { msg?: string }) => (item.msg || '').replace(/^Value error, /, '')).filter(Boolean).join('；')
        : parsed.detail || errText;
    } catch (e) {
    }
    throw new ChatSendError(detail || `HTTP Error ${response.status}`, response.status);
  }
  if (!response.body) {
    throw new Error('ReadableStream not supported by browser');
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8');
  const parser = createSseParser(({ event, data }) => {
    let parsedData: unknown;
    try {
      parsedData = parseSseData(data);
    } catch (e) {
      console.warn('Failed to parse SSE data:', data, e);
      return;
    }
    onEvent({ event: event as StreamEvent['event'], data: parsedData });
  });
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    parser.push(decoder.decode(value, { stream: true }));
  }
  parser.push(decoder.decode());
};
export const chatService = {
  async getChatOptions(): Promise<ChatOptions> {
    const response = await api.get<ChatOptions>('/chat/models');
    return response.data;
  },
  async sendMessageStream(
    content: string,
    conversationId: number | null,
    connection_id: number,
    model_name: string,
    reasoning_effort: string,
    mode: ChatMode,
    allowWeb: boolean,
    onEvent: (event: StreamEvent) => void,
    signal?: AbortSignal,
    attachments?: ChatAttachment[],
    retryMessageId?: number | null
  ): Promise<void> {
    const payloadAttachments = attachments?.map(a => ({
      filename: a.filename,
      file_type: a.file_type,
      file_size: a.file_size,
      data_url: a.data_url,
      content: a.content
    })) || [];
    const body = JSON.stringify({
      content,
      conversation_id: conversationId,
      connection_id,
      model_name,
      reasoning_effort,
      mode,
      allow_web: allowWeb,
      attachments: payloadAttachments,
      retry_message_id: retryMessageId ?? null
    });
    await readEventStream((token) => fetch(`${API_BASE_URL}/chat/send`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body,
      signal
    }), onEvent);
  },
  async listGenerations(): Promise<ActiveGeneration[]> {
    const response = await api.get<{ generations: ActiveGeneration[] }>('/chat/generations');
    return response.data.generations;
  },
  async followGeneration(conversationId: number, onEvent: (event: StreamEvent) => void, signal: AbortSignal): Promise<void> {
    await readEventStream((token) => fetch(`${API_BASE_URL}/chat/conversations/${conversationId}/generation`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      signal
    }), onEvent);
  },
  async stopGeneration(conversationId: number): Promise<void> {
    await api.post(`/chat/conversations/${conversationId}/generation/stop`);
  },
  async deleteConversation(conversationId: number): Promise<{ message: string }> {
    const response = await api.delete<{ message: string }>(`/chat/conversations/${conversationId}`);
    return response.data;
  },
  async getTools(): Promise<{ status: string; tools: any[] }> {
    const response = await api.get<{ status: string; tools: any[] }>('/chat/tools');
    return response.data;
  },
  async resolveApproval(approvalId: string, approved: boolean, remember: boolean): Promise<{ approval_id: string; approved: boolean; remember: boolean }> {
    const response = await api.post<{ approval_id: string; approved: boolean; remember: boolean }>(
      `/chat/approvals/${encodeURIComponent(approvalId)}`,
      { approved, remember }
    );
    return response.data;
  },
  async answerQuestion(questionId: string, answer: string): Promise<{ question_id: string; answered: boolean }> {
    const response = await api.post<{ question_id: string; answered: boolean }>(
      `/chat/questions/${encodeURIComponent(questionId)}`,
      { answer }
    );
    return response.data;
  },
  async listConversationFiles(conversationId: number): Promise<ConversationFile[]> {
    const response = await api.get<{ files: ConversationFile[] }>(`/chat/conversations/${conversationId}/files`);
    return response.data.files;
  },
  async downloadConversationFile(fileId: number): Promise<Blob> {
    const response = await api.get<Blob>(`/chat/files/${fileId}`, { responseType: 'blob' });
    return response.data;
  },
  async deleteConversationFile(fileId: number): Promise<void> {
    await api.delete(`/chat/files/${fileId}`);
  },
  conversationFilePreview(file: { id: number; filename: string }): PreviewSource {
    return {
      filename: file.filename,
      load: async () => (await api.get<FilePreview>(`/chat/files/${file.id}/preview`)).data,
      page: async (pageNumber, signal) => (await api.get<Blob>(`/chat/files/${file.id}/pages/${pageNumber}`, { responseType: 'blob', signal })).data,
      viewUrl: async (runScripts) => {
        const { data } = await api.post<{ token: string }>(`/chat/files/${file.id}/view-token`, { run_scripts: runScripts });
        return `${API_BASE_URL}/chat/files/${file.id}/view?token=${encodeURIComponent(data.token)}`;
      },
    };
  }
};
export const documentService = {
  async uploadDocument(file: File): Promise<any> {
    const formData = new FormData();
    formData.append('file', file);
    const response = await api.post<any>('/documents/upload', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    });
    return response.data;
  },
  async uploadDocuments(files: File[]): Promise<any> {
    const formData = new FormData();
    files.forEach((f) => formData.append('file', f));
    const response = await api.post<any>('/documents/upload', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    });
    return response.data;
  },
  async getDocuments(): Promise<any[]> {
    const response = await api.get<any[]>('/documents/');
    return response.data;
  },
  async deleteDocument(documentId: number): Promise<any> {
    const response = await api.delete<any>(`/documents/${documentId}`);
    return response.data;
  },
  documentPreview(doc: { id: number; filename: string }): PreviewSource {
    return {
      filename: doc.filename,
      load: async () => (await api.get<FilePreview>(`/documents/${doc.id}/preview`)).data,
      page: async (pageNumber, signal) => (await api.get<Blob>(`/documents/${doc.id}/pages/${pageNumber}`, { responseType: 'blob', signal })).data,
    };
  }
};
export const adminService = {
  async getUsers(): Promise<User[]> {
    const response = await api.get<User[]>('/admin/users');
    return response.data;
  },
  async getStatistics(): Promise<any> {
    const response = await api.get<any>('/admin/statistics');
    return response.data;
  },
  async updateUser(userId: number, userData: Partial<User>): Promise<User> {
    const response = await api.put<User>(`/admin/users/${userId}`, userData);
    return response.data;
  },
  async deleteUser(userId: number): Promise<any> {
    const response = await api.delete<any>(`/admin/users/${userId}`);
    return response.data;
  },
  async createUser(payload: { username: string; email: string; password: string; is_admin: boolean }): Promise<User> {
    const response = await api.post<User>('/admin/users', payload);
    return response.data;
  },
  async resetPassword(userId: number, newPassword: string): Promise<{ message: string }> {
    const response = await api.put<{ message: string }>(`/admin/users/${userId}/password`, { new_password: newPassword });
    return response.data;
  },
  async getUserConnections(userId: number): Promise<UserConnectionAccess> {
    const response = await api.get<UserConnectionAccess>(`/admin/users/${userId}/llm-connections`);
    return response.data;
  },
  async updateUserConnections(userId: number, sharedConnectionIds: number[]): Promise<UserConnectionAccess> {
    const response = await api.put<UserConnectionAccess>(`/admin/users/${userId}/llm-connections`, {
      shared_connection_ids: sharedConnectionIds,
    });
    return response.data;
  }
};
export interface LlmProviderPreset {
  provider: string;
  label: string;
  api_base: string;
  models: string[];
  requires_api_key: boolean;
  uses_max_output_tokens: boolean;
  can_omit_reasoning_effort: boolean;
}
export interface LlmConnectionItem {
  id: number;
  name: string;
  provider: string;
  api_base: string;
  models: string[];
  max_output_tokens: number | null;
  omit_reasoning_effort: boolean;
  has_api_key: boolean;
  scope: 'personal' | 'shared';
  allowed_user_ids?: number[] | null;
  created_at: string;
  updated_at: string;
}
export interface LlmConnectionPayload {
  name?: string;
  provider?: string;
  api_base?: string;
  api_key?: string;
  models?: string[];
  max_output_tokens?: number | null;
  omit_reasoning_effort?: boolean;
  allowed_user_ids?: number[];
}
export const llmConnectionService = {
  async getProviders(): Promise<LlmProviderPreset[]> {
    const response = await api.get<{ providers: LlmProviderPreset[] }>('/llm-connections/providers');
    return response.data.providers;
  },
  async getMine(): Promise<{ personal: LlmConnectionItem[]; shared: ChatConnectionOption[] }> {
    const response = await api.get<{ personal: LlmConnectionItem[]; shared: ChatConnectionOption[] }>('/llm-connections');
    return response.data;
  },
  async create(payload: LlmConnectionPayload): Promise<LlmConnectionItem> {
    const response = await api.post<LlmConnectionItem>('/llm-connections', payload);
    return response.data;
  },
  async update(connectionId: number, payload: LlmConnectionPayload): Promise<LlmConnectionItem> {
    const response = await api.put<LlmConnectionItem>(`/llm-connections/${connectionId}`, payload);
    return response.data;
  },
  async remove(connectionId: number): Promise<{ message: string }> {
    const response = await api.delete<{ message: string }>(`/llm-connections/${connectionId}`);
    return response.data;
  },
  async test(connectionId: number, modelName: string): Promise<{ ok: boolean; reply?: string; error?: string }> {
    const response = await api.post<{ ok: boolean; reply?: string; error?: string }>(
      `/llm-connections/${connectionId}/test`,
      { model_name: modelName }
    );
    return response.data;
  },
  async discoverModels(payload: { provider: string; api_base: string; api_key?: string; connection_id?: number }): Promise<string[]> {
    const response = await api.post<{ models: string[] }>('/llm-connections/discover-models', payload);
    return response.data.models;
  },
  async getShared(): Promise<LlmConnectionItem[]> {
    const response = await api.get<{ connections: LlmConnectionItem[] }>('/admin/llm-connections');
    return response.data.connections;
  },
  async createShared(payload: LlmConnectionPayload): Promise<LlmConnectionItem> {
    const response = await api.post<LlmConnectionItem>('/admin/llm-connections', payload);
    return response.data;
  },
  async updateShared(connectionId: number, payload: LlmConnectionPayload): Promise<LlmConnectionItem> {
    const response = await api.put<LlmConnectionItem>(`/admin/llm-connections/${connectionId}`, payload);
    return response.data;
  },
  async removeShared(connectionId: number): Promise<{ message: string }> {
    const response = await api.delete<{ message: string }>(`/admin/llm-connections/${connectionId}`);
    return response.data;
  }
};
export interface SystemModelAssignment {
  connection_id: number;
  model_name: string;
  reasoning_effort: string;
}
export interface SystemModels {
  document_summary: SystemModelAssignment | null;
  pdf_ocr: SystemModelAssignment | null;
}
const readInstructions = async (path: string): Promise<string> => {
  const response = await api.get<{ content: string }>(path);
  return response.data.content;
};
const writeInstructions = async (path: string, content: string): Promise<string> => {
  const response = await api.put<{ content: string }>(path, { content });
  return response.data.content;
};
export const instructionsService = {
  getPersonal: () => readInstructions('/chat/instructions'),
  savePersonal: (content: string) => writeInstructions('/chat/instructions', content),
  getOrganization: () => readInstructions('/admin/agent-instructions'),
  saveOrganization: (content: string) => writeInstructions('/admin/agent-instructions', content),
};
export const systemModelService = {
  async get(): Promise<SystemModels> {
    const response = await api.get<SystemModels>('/admin/system-models');
    return response.data;
  },
  async update(payload: SystemModels): Promise<SystemModels> {
    const response = await api.put<SystemModels>('/admin/system-models', payload);
    return response.data;
  }
};
export interface CustomApiToolItem {
  id: number;
  name: string;
  display_name: string;
  description: string;
  category: string;
  method: string;
  url: string;
  base_url?: string | null;
  path?: string | null;
  headers?: Record<string, string> | null;
  auth_type: string;
  auth_config?: Record<string, any> | null;
  parameters_schema?: Record<string, any> | null;
  request_body_schema?: Record<string, any> | null;
  param_locations?: Record<string, string> | null;
  response_mapping?: string | null;
  is_enabled: boolean;
  requires_approval: boolean;
  timeout: number;
  spec_version?: string | null;
  created_at: string;
  updated_at: string;
}
export const apiToolService = {
  async parseOpenApiSpec(spec_content_or_url: string, default_base_url: string | undefined, overlays: string[]): Promise<{ status: string; data: any }> {
    const response = await api.post<{ status: string; data: any }>('/api-tools/parse-spec', {
      spec_content_or_url,
      default_base_url,
      overlays,
    });
    return response.data;
  },
  async importTools(importData: {
    tools: any[];
    global_base_url?: string;
    global_headers?: Record<string, string>;
    global_auth_type?: string;
    global_auth_config?: Record<string, any>;
  }): Promise<{ status: string; message: string; imported: number; updated: number }> {
    const response = await api.post<{ status: string; message: string; imported: number; updated: number }>(
      '/api-tools/import',
      importData
    );
    return response.data;
  },
  async getTools(params?: { category?: string; is_enabled?: boolean; search?: string }): Promise<{ status: string; total: number; tools: CustomApiToolItem[] }> {
    const response = await api.get<{ status: string; total: number; tools: CustomApiToolItem[] }>('/api-tools', {
      params,
    });
    return response.data;
  },
  async createTool(toolData: any): Promise<{ status: string; message: string; tool: CustomApiToolItem }> {
    const response = await api.post<{ status: string; message: string; tool: CustomApiToolItem }>(
      '/api-tools',
      toolData
    );
    return response.data;
  },
  async updateTool(toolId: number, toolData: any): Promise<{ status: string; message: string; tool: CustomApiToolItem }> {
    const response = await api.put<{ status: string; message: string; tool: CustomApiToolItem }>(
      `/api-tools/${toolId}`,
      toolData
    );
    return response.data;
  },
  async toggleTool(toolId: number): Promise<{ status: string; is_enabled: boolean; message: string }> {
    const response = await api.patch<{ status: string; is_enabled: boolean; message: string }>(
      `/api-tools/${toolId}/toggle`
    );
    return response.data;
  },
  async deleteTool(toolId: number): Promise<{ status: string; message: string }> {
    const response = await api.delete<{ status: string; message: string }>(`/api-tools/${toolId}`);
    return response.data;
  },
  async testTool(toolId: number, argumentsData: Record<string, any>): Promise<{ status: string; tool_name: string; result: any }> {
    const response = await api.post<{ status: string; tool_name: string; result: any }>(
      `/api-tools/${toolId}/test`,
      { arguments: argumentsData }
    );
    return response.data;
  }
};
export interface McpServerItem {
  id: number;
  name: string;
  display_name: string;
  description?: string | null;
  transport_type: string;
  command?: string | null;
  args?: string[] | null;
  env_vars?: Record<string, string> | null;
  url?: string | null;
  headers?: Record<string, string> | null;
  is_enabled: boolean;
  requires_approval: boolean;
  status: string;
  last_error?: string | null;
  discovered_tools?: any[] | null;
  discovered_resources?: { uri: string; name: string; description?: string | null; mimeType?: string | null }[];
  discovered_prompts?: { name: string; description?: string | null; arguments: { name: string; description?: string | null; required: boolean }[] }[];
  oauth_client?: { client_id: string; client_secret: string; scope: string; client_issuer?: string } | null;
  oauth_authorized?: boolean;
  timeout: number;
  created_at: string;
  updated_at: string;
}
export interface McpToolChanges {
  added: string[];
  removed: string[];
  changed: { name?: string; uri?: string; before: Record<string, unknown>; after: Record<string, unknown> }[];
}
export interface McpDiscoveryResult {
  status: string;
  message: string;
  tools_count: number;
  tools: any[];
  tool_changes: McpToolChanges;
  resource_changes: McpToolChanges;
  prompt_changes: McpToolChanges;
  approval_reset: boolean;
  server: McpServerItem;
}
export const mcpService = {
  async getPresets(): Promise<{ status: string; presets: any[] }> {
    const response = await api.get<{ status: string; presets: any[] }>('/mcp/presets');
    return response.data;
  },
  async getServers(params?: { is_enabled?: boolean }): Promise<{ status: string; total: number; servers: McpServerItem[] }> {
    const response = await api.get<{ status: string; total: number; servers: McpServerItem[] }>('/mcp/servers', {
      params,
    });
    return response.data;
  },
  async createServer(serverData: any): Promise<{ status: string; message: string; server: McpServerItem }> {
    const response = await api.post<{ status: string; message: string; server: McpServerItem }>(
      '/mcp/servers',
      serverData
    );
    return response.data;
  },
  async updateServer(serverId: number, serverData: any): Promise<{ status: string; message: string; server: McpServerItem }> {
    const response = await api.put<{ status: string; message: string; server: McpServerItem }>(
      `/mcp/servers/${serverId}`,
      serverData
    );
    return response.data;
  },
  async deleteServer(serverId: number): Promise<{ status: string; message: string }> {
    const response = await api.delete<{ status: string; message: string }>(`/mcp/servers/${serverId}`);
    return response.data;
  },
  async discoverServer(serverId: number): Promise<McpDiscoveryResult> {
    const response = await api.post<McpDiscoveryResult>(`/mcp/servers/${serverId}/discover`);
    return response.data;
  },
  async toggleServer(serverId: number): Promise<{ status: string; is_enabled: boolean; message: string }> {
    const response = await api.patch<{ status: string; is_enabled: boolean; message: string }>(
      `/mcp/servers/${serverId}/toggle`
    );
    return response.data;
  },
  async testTool(serverId: number, toolName: string, argumentsData: Record<string, any>): Promise<{ status: string; tool_name: string; result: any }> {
    const response = await api.post<{ status: string; tool_name: string; result: any }>(
      `/mcp/servers/${serverId}/tools/${encodeURIComponent(toolName)}/test`,
      { arguments: argumentsData }
    );
    return response.data;
  },
  async startOAuth(serverId: number): Promise<{ status: string; issuer: string; authorization_url: string }> {
    const response = await api.post<{ status: string; issuer: string; authorization_url: string }>(`/mcp/servers/${serverId}/oauth/start`);
    return response.data;
  },
  async revokeOAuth(serverId: number): Promise<{ status: string; message: string; server: McpServerItem }> {
    const response = await api.delete<{ status: string; message: string; server: McpServerItem }>(`/mcp/servers/${serverId}/oauth`);
    return response.data;
  }
};
export interface AgentSkillItem {
  id: number;
  name: string;
  description: string;
  license?: string | null;
  compatibility?: string | null;
  metadata?: Record<string, string> | null;
  allowed_tools?: string | null;
  warnings: string[];
  is_enabled: boolean;
  allow_scripts: boolean;
  preapprove_tools: boolean;
  allowed_user_ids: number[] | null;
  files_present: boolean;
  created_at: string;
  updated_at: string;
}
export interface SkillFolderUploadResult {
  status: string;
  message: string;
  skills: AgentSkillItem[];
  skipped: { path: string; reason: string; conflict: boolean }[];
}
export interface AgentSkillDetail extends AgentSkillItem {
  body: string | null;
  load_error?: string;
  resources: string[];
  resources_truncated: boolean;
}
export interface EnabledSkill {
  name: string;
  description: string;
}
export const skillService = {
  async getSkills(): Promise<{ status: string; total: number; skills: AgentSkillItem[] }> {
    const response = await api.get<{ status: string; total: number; skills: AgentSkillItem[] }>('/skills');
    return response.data;
  },
  async getEnabledSkills(): Promise<{ status: string; skills: EnabledSkill[] }> {
    const response = await api.get<{ status: string; skills: EnabledSkill[] }>('/skills/enabled');
    return response.data;
  },
  async getSkill(skillId: number): Promise<{ status: string; skill: AgentSkillDetail }> {
    const response = await api.get<{ status: string; skill: AgentSkillDetail }>(`/skills/${skillId}`);
    return response.data;
  },
  async uploadSkill(file: File, replace: boolean): Promise<{ status: string; message: string; skill: AgentSkillItem }> {
    const formData = new FormData();
    formData.append('file', file);
    const response = await api.post<{ status: string; message: string; skill: AgentSkillItem }>('/skills/upload', formData, {
      params: { replace },
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    });
    return response.data;
  },
  async uploadSkillFolder(entries: { file: File; path: string }[], replace: boolean): Promise<SkillFolderUploadResult> {
    const formData = new FormData();
    entries.forEach(({ file, path }) => formData.append('files', file, path));
    const response = await api.post<SkillFolderUploadResult>('/skills/upload-folder', formData, {
      params: { replace },
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    });
    return response.data;
  },
  async toggleSkill(skillId: number): Promise<{ status: string; is_enabled: boolean; message: string }> {
    const response = await api.patch<{ status: string; is_enabled: boolean; message: string }>(`/skills/${skillId}/toggle`);
    return response.data;
  },
  async updateSkillSettings(
    skillId: number,
    settings: { allow_scripts?: boolean; preapprove_tools?: boolean; allowed_user_ids?: number[] }
  ): Promise<{ status: string; message: string; skill: AgentSkillItem }> {
    const response = await api.patch<{ status: string; message: string; skill: AgentSkillItem }>(`/skills/${skillId}/settings`, settings);
    return response.data;
  },
  async deleteSkill(skillId: number): Promise<{ status: string; message: string }> {
    const response = await api.delete<{ status: string; message: string }>(`/skills/${skillId}`);
    return response.data;
  }
};
export default api;
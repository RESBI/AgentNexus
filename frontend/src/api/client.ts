import type {
  AgentKey,
  AgentKeyCreated,
  ChatMessage,
  ExtensionItem,
  ExtensionKind,
  FileMeta,
  SessionItem,
  SystemConfig,
  TaskItem,
} from '../types';

const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined) || '';

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  if (res.status === 204) {
    return undefined as unknown as T;
  }
  return res.json() as Promise<T>;
}

export function buildWsUrl(path: string): string {
  if (API_BASE.startsWith('http')) {
    return `${API_BASE.replace(/^http/, 'ws')}${path}`;
  }
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${window.location.host}${path}`;
}

export const api = {
  // Keys
  listKeys: () => request<AgentKey[]>('/api/v1/keys'),
  createKey: (payload: {
    name: string;
    description: string;
    allowed_extensions: ExtensionKind[];
  }) => request<AgentKeyCreated>('/api/v1/keys', { method: 'POST', body: JSON.stringify(payload) }),
  rotateKey: (id: string) => request<AgentKeyCreated>(`/api/v1/keys/${id}/rotate`, { method: 'POST' }),
  revokeKey: (id: string) => request<AgentKey>(`/api/v1/keys/${id}/revoke`, { method: 'POST' }),
  deleteKey: (id: string) => request<void>(`/api/v1/keys/${id}`, { method: 'DELETE' }),

  // Sessions & Messages
  listSessions: () => request<SessionItem[]>('/api/v1/sessions'),
  createSession: (payload: { title: string; agent_key_id?: string | null }) =>
    request<SessionItem>('/api/v1/sessions', { method: 'POST', body: JSON.stringify(payload) }),
  updateSession: (id: string, payload: { title?: string; agent_key_id?: string | null }) =>
    request<SessionItem>(`/api/v1/sessions/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  deleteSession: (id: string) => request<void>(`/api/v1/sessions/${id}`, { method: 'DELETE' }),
  listMessages: (sessionId: string) => request<ChatMessage[]>(`/api/v1/sessions/${sessionId}/messages`),
  sendMessage: (
    sessionId: string,
    payload: {
      content: string;
      agent_key_id?: string | null;
      attachment_ids?: string[];
      extensions?: Record<string, unknown>;
    }
  ) =>
    request<{ user_message: ChatMessage; assistant_message: ChatMessage; task: TaskItem }>(
      `/api/v1/sessions/${sessionId}/messages`,
      { method: 'POST', body: JSON.stringify(payload) }
    ),

  // Tasks
  cancelTask: (taskId: string) => request<TaskItem>(`/api/v1/tasks/${taskId}/cancel`, { method: 'POST' }),

  // Files
  uploadFile: (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return request<FileMeta>('/api/v1/files/upload', { method: 'POST', body: fd });
  },

  // Config
  getConfig: () => request<SystemConfig>('/api/v1/config'),
  updateConfig: (payload: Partial<SystemConfig>) =>
    request<SystemConfig>('/api/v1/config', { method: 'PUT', body: JSON.stringify(payload) }),

  // Extensions
  listExtensions: () => request<ExtensionItem[]>('/api/v1/extensions'),
  createExtension: (payload: {
    kind: ExtensionKind;
    name: string;
    description: string;
    endpoint: string;
    enabled: boolean;
    config: Record<string, unknown>;
  }) => request<ExtensionItem>('/api/v1/extensions', { method: 'POST', body: JSON.stringify(payload) }),
  updateExtension: (id: string, payload: Partial<ExtensionItem>) =>
    request<ExtensionItem>(`/api/v1/extensions/${id}`, { method: 'PUT', body: JSON.stringify(payload) }),
  deleteExtension: (id: string) => request<void>(`/api/v1/extensions/${id}`, { method: 'DELETE' }),
  testExtension: (id: string) =>
    request<{ id: string; status: string; detail: string }>(`/api/v1/extensions/${id}/test`, {
      method: 'POST',
    }),
};

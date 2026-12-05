export type ExtensionKind = 'mcp' | 'sandbox' | 'compute';

export interface AgentKey {
  id: string;
  name: string;
  description: string;
  key_prefix: string;
  status: 'active' | 'revoked';
  online: boolean;
  allowed_extensions: ExtensionKind[];
  capabilities: Record<string, unknown>;
  metadata: Record<string, unknown>;
  created_at: string;
  last_seen_at: string | null;
}

export interface AgentKeyCreated extends AgentKey {
  plaintext_key: string;
}

export interface FileMeta {
  id: string;
  original_name: string;
  mime_type: string;
  size_bytes: number;
  sha256: string;
  is_image: boolean;
  uploaded_by: string;
  download_url: string;
  created_at: string;
}

export interface SessionItem {
  id: string;
  title: string;
  agent_key_id: string | null;
  config: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface ChatMessage {
  id: string;
  session_id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
  task_id: string | null;
  attachments: FileMeta[];
  created_at: string;
}

export interface TaskItem {
  id: string;
  session_id: string;
  agent_key_id: string;
  user_message_id: string | null;
  assistant_message_id: string | null;
  prompt: string;
  status: 'queued' | 'assigned' | 'running' | 'completed' | 'failed' | 'cancelled';
  input_files: FileMeta[];
  output_files: FileMeta[];
  output_text: string;
  extensions: Record<string, unknown>;
  error_message: string | null;
  timeout_sec: number;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface SystemConfig {
  server_name: string;
  default_timeout_sec: number;
  max_upload_mb: number;
  default_agent_key_id: string | null;
  stream_flush_ms: number;
  allow_http_pull: boolean;
}

export interface ExtensionItem {
  id: string;
  kind: ExtensionKind;
  name: string;
  description: string;
  endpoint: string;
  enabled: boolean;
  config: Record<string, unknown>;
  health_status: string;
  last_checked_at: string | null;
  created_at: string;
  updated_at: string;
}

export type ActiveTab = 'chat' | 'keys' | 'extensions' | 'settings';

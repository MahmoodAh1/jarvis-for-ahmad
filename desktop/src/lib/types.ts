export type Role = "user" | "assistant";

export type VoiceState = "idle" | "listening" | "thinking" | "speaking";

export interface Attachment {
  name: string;
  path: string;
  size: number;
  isImage: boolean;
  previewUrl?: string;
}

export interface ChatMessage {
  id: string;
  role: Role;
  content: string;
  streaming?: boolean;
  attachments?: Attachment[];
  createdAt: number;
}

export interface MemoryRecord {
  id: string;
  type: string;
  content: string;
  importance: number;
  created_at: string;
}

export interface PluginInfo {
  name: string;
  version: string;
  state: string;
  source: string;
  detail: string;
}

export interface ToolInfo {
  name: string;
  description: string;
  tier: string;
}

export interface UsageInfo {
  calls: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
}

export interface SettingsInfo {
  profile: string;
  models: { chat: string; fast: string; vision: string };
  voice: { enabled: boolean; wake_words: string[]; voice_id: string };
  theme: string;
}

export interface ConfirmRequest {
  id: string;
  description: string;
}

export interface ToolActivity {
  tool: string;
  isError: boolean;
  preview: string;
}

export type AgentState = 'idle' | 'connecting' | 'listening' | 'thinking' | 'speaking' | 'error';

export interface SessionInfo {
  session_id: string;
  room_name: string;
  identity: string;
  token: string;
  livekit_url: string;
  proactive_mode: boolean;
}

export interface TranscriptMessage {
  id: string;
  role: 'user' | 'assistant' | 'system';
  text: string;
  ts: number;
  final: boolean;
  streaming?: boolean;
  language?: string | null;
}

export interface ConfigInfo {
  app_env: string;
  livekit_configured: boolean;
  electronhub_configured: boolean;
  electronhub_model: string;
  sarvam_configured: boolean;
  sarvam_tts_model: string;
  sarvam_tts_speaker: string;
  sarvam_tts_language: string;
  proactive_mode: boolean;
  proactive_silence_seconds: number;
  proactive_cooldown_seconds: number;
  max_proactive_messages: number;
  user_interrupt_enabled: boolean;
  stt_model: string;
  stt_language?: string;
  default_language?: string;
  supported_languages?: string[];
  enable_code_switching?: boolean;
  default_tts_language?: string;
  llm_rate_limit_max_retries?: number;
  llm_streaming_enabled?: boolean;
  tts_streaming_enabled?: boolean;
  screen_share_enabled?: boolean;
}

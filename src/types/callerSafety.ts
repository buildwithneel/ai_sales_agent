export type SafetyLanguage = 'en' | 'hi' | 'hinglish' | 'gu';

export interface CallerSafetySettings {
  id: string;
  business_id: string;
  enabled: boolean;
  monitor_caller: boolean;
  monitor_agent: boolean;
  supported_languages: SafetyLanguage[];
  warning_threshold: number;
  block_threshold: number;
  strike_window_days: number;
  default_block_hours: number;
  min_confidence: number;
  severe_threat_immediate_block: boolean;
  updated_by?: string | null;
  updated_at?: string | null;
}

export interface CallerSafetySettingsUpdatePayload {
  enabled?: boolean;
  monitor_caller?: boolean;
  monitor_agent?: boolean;
  supported_languages?: SafetyLanguage[];
  warning_threshold?: number;
  block_threshold?: number;
  strike_window_days?: number;
  default_block_hours?: number;
  min_confidence?: number;
  severe_threat_immediate_block?: boolean;
}

export interface CallerViolation {
  id: string;
  business_id: string;
  call_id?: string | null;
  lead_id?: string | null;
  call_session_ref?: string | null;
  caller_phone?: string | null;
  speaker: 'caller' | 'agent' | 'unknown' | string;
  speaker_confidence?: number | null;
  incident_type: 'caller_violation' | 'ai_output_incident' | string;
  language: string;
  category: string;
  target?: string | null;
  severity: 'low' | 'medium' | 'high' | 'critical' | string;
  confidence: number;
  is_quoted: boolean;
  is_negated: boolean;
  is_targeted: boolean;
  matched_terms: string[];
  transcript_excerpt: string;
  normalized_excerpt?: string | null;
  context_window?: Array<{ speaker?: string; text?: string }> | null;
  evidence?: string | null;
  recommended_action: string;
  enforcement_action: string;
  strike_status: 'none' | 'active' | 'expired' | 'revoked' | string;
  review_status: 'pending' | 'confirmed' | 'dismissed' | 'auto_resolved' | string;
  reviewed_by?: string | null;
  reviewed_at?: string | null;
  review_reason?: string | null;
  created_at: string;
}

export interface CallerBlocklistEntry {
  id: string;
  business_id: string;
  caller_phone: string;
  block_type: 'temporary' | 'permanent' | string;
  status: 'active' | 'expired' | 'revoked' | string;
  source: 'automatic' | 'manual' | 'severe_threat' | string;
  reason: string;
  violation_id?: string | null;
  violation_count?: number;
  created_by?: string | null;
  blocked_at: string;
  expires_at?: string | null;
  revoked_at?: string | null;
  revoked_by?: string | null;
  revoke_reason?: string | null;
  created_at: string;
}

export interface CallerSafetyEventItem {
  id: string;
  event_type: string;
  caller_phone?: string | null;
  call_id?: string | null;
  violation_id?: string | null;
  block_id?: string | null;
  details?: Record<string, unknown> | null;
  created_at: string;
}

export interface CallerSafetyStatistics {
  business_id: string;
  caller_violations_count: number;
  ai_output_incidents_count: number;
  active_blocks_count: number;
  active_strikes_count: number;
  warnings_issued_count: number;
  confirmed_count: number;
  dismissed_count: number;
  pending_review_count: number;
  false_positive_rate: number;
  violations_by_language: Record<string, number>;
  violations_by_severity: Record<string, number>;
  recent_events: CallerSafetyEventItem[];
}

export interface PaginatedResult<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

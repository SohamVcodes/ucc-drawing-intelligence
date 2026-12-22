export type NavSection =
  | "dashboard"
  | "projects"
  | "extraction"
  | "viewer"
  | "review"
  | "categories"
  | "history"
  | "analytics"
  | "exports"
  | "admin"
  | "settings";

export type UserRole = "member" | "admin";

export interface AuthUser {
  id: number;
  full_name: string;
  email: string;
  role: UserRole;
  department: string | null;
  is_active: boolean;
  created_at: string | null;
  last_login_at: string | null;
}

export interface JoinCodeStatus {
  department: string;
  is_configured: boolean;
  code_preview: string;
  updated_by: string;
  updated_at: string | null;
}

export const UCC_DEPARTMENTS: string[] = [
  "Electrical Engineering",
  "Piping Engineering",
  "Pipe Support Engineering",
  "Structural & Physical Design",
  "System Engineering",
  "GPD",
  "Plakon",
];

export type TrackerProfileKey = "GENERAL" | "PIPE_SUPPORT" | "GPD";

export interface DocumentItem {
  id: number;
  file_name: string;
  file_ext: string;
  file_size_bytes: number;
  page_count: number;
  detected_discipline: string;
  confirmed_discipline: string | null;
  tracker_profile?: TrackerProfileKey;
  suggested_profile?: TrackerProfileKey;
  profile_confirmed?: boolean;
  source_folder_path?: string;
  folder_contract_hint?: string;
  folder_wo_hint?: string;
  folder_ecr_hint?: string;
  folder_date_hint?: string;
  ucw_rating?: number | null;
  designer_override: string | null;
  checker_override: string | null;
  processing_status: string;
  cloud_consent_confirmed: boolean;
}

export interface ProjectItem {
  id: number;
  project_date: string;
  contract_number: string;
  plant_name: string;
  epod_wo_number: string;
  scope_of_work: string;
  ucc_i_designer: string;
  ucc_i_checker: string;
  default_discipline: string | null;
  tracker_profile?: TrackerProfileKey;
  profile_confirmed?: boolean;
  ecr_number?: string;
  ucw_rating?: number | null;
  colour_profile_id?: number | null;
  notes: string;
  created_at: string | null;
  documents: DocumentItem[];
}

export interface CandidateItem {
  id: number;
  candidate_uid: string;
  project_id: number;
  document_id: number;
  file_name: string;
  page_number: number;
  engineering_discipline: string;
  profile_key?: TrackerProfileKey;
  ecr_number?: string;
  ucw_rating?: number | null;
  scope_of_work?: string;
  drawing_number: string;
  drawing_title: string;
  revision: string;
  candidate_type: string;
  is_genuine_comment: boolean;
  semantic_classification?: string;
  is_actionable_error?: boolean;
  detected_colour?: string;
  colour_rgb?: Record<string, any>;
  colour_interpreted_meaning?: string;
  colour_convention_profile?: string;
  colour_priority_source?: string;
  original_comment: string;
  normalized_interpretation: string;
  markup_type: string;
  associated_symbol: string;
  referenced_element: string;
  reviewer_name: string;
  category_id: number | null;
  error_category_name: string;
  error_code: number | null;
  bbox: [number, number, number, number];
  confidence_components: Record<string, number | null>;
  overall_confidence: number;
  approval_status: string;
  review_required: boolean;
  uncertainty_reason: string;
  source_type: string;
  ai_prediction?: Record<string, any>;
  duplicate_of_id?: number | null;
  similarity_group_id: number | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface ErrorCategoryItem {
  id: number;
  profile_key?: TrackerProfileKey;
  category_uid?: string;
  category_tier?: "broad" | "specific";
  error_code: number | null;
  name: string;
  description: string;
  examples: string;
  keywords: string[];
  discipline_mappings: string[];
  broad_classification_id: number | null;
  broad_classification_name: string;
  confidence_threshold_override: number | null;
  is_active: boolean;
  version: number;
  mapped_to_category_id: number | null;
}

export interface ColourRuleItem {
  id: number;
  profile_id: number;
  colour_name: string;
  meaning: string;
  semantic_classification: string;
  requires_action: boolean;
  is_enabled: boolean;
  notes: string;
}

export interface ColourProfileItem {
  id: number;
  name: string;
  description: string;
  priority_tier: string;
  scope_project_id: number | null;
  scope_discipline: string | null;
  scope_reviewer: string | null;
  is_default_ucc: boolean;
  is_active: boolean;
  rules: ColourRuleItem[];
}

export interface CorrectiveActionItem {
  id: number;
  profile_key: TrackerProfileKey;
  error_code: number | null;
  category_name: string;
  error_description: string;
  frequency: number | null;
  responsible_lead: string;
  nomination: string;
  corrective_actions: string;
  urgency: number | null;
  impact: number | null;
  implementation_ease: number | null;
  totals: number | null;
  completion_date: string;
  status: string;
  source_sheet: string;
  is_historical_reference: boolean;
}

export interface SymbolItem {
  id: number;
  discipline: string;
  symbol_name: string;
  meaning: string;
  aliases: string[];
  legend_source: string;
  image_path: string;
  is_active: boolean;
}

export interface ExtractionJob {
  id: number;
  job_uid: string;
  project_id: number;
  document_id: number;
  file_name: string;
  provider: string;
  model_name: string;
  page_start: number;
  page_end: number;
  total_pages: number;
  processed_pages: number;
  status: string;
  failed_pages: Array<{ page: number; error: string }>;
  stats: Record<string, number>;
  token_usage?: {
    input_tokens: number;
    output_tokens: number;
    total_tokens: number;
    estimated_cost_usd: number;
    cached_hits: number;
  };
  error_message: string;
  error_kind?: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface AppSettings {
  api_key_configured: boolean;
  api_key_masked: string;
  openai_api_key_configured: boolean;
  openai_api_key_masked: string;
  anthropic_api_key_configured: boolean;
  anthropic_api_key_masked: string;
  custom_api_key_configured: boolean;
  custom_api_key_masked: string;
  ai_provider: "gemini" | "openai" | "anthropic" | "openai_compatible" | string;
  gemini_model: string;
  openai_model: string;
  anthropic_model: string;
  custom_api_base_url: string;
  custom_api_model: string;
  auto_approval_threshold: number;
  discipline_thresholds: Record<string, number>;
  confidence_weights: Record<string, number>;
  scope_options: string[];
  cloud_consent_required: boolean;
  retention_days: number;
}

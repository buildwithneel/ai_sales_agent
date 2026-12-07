export type BusinessAnalysisStatus = 'pending' | 'analyzing' | 'ready' | 'failed';

export interface BackendBusinessOffering {
  id?: string | null;
  name: string;
  type?: string | null;
  description?: string | null;
  customer_problem?: string | null;
  usp?: string | null;
  pricing_model?: string | null;
  price_range?: string | null;
}

export interface BackendIdealCustomer {
  company_sizes: string[];
  industries: string[];
  buyer_personas: string[];
  target_regions: string[];
  locations: string[];
  pain_points: string[];
  buying_triggers: string[];
}

export interface BackendSalesPreferences {
  tone: string;
  languages: string[];
  primary_language?: string | null;
  calling_preference?: string | null;
  follow_up_preference?: string | null;
  business_hours_start?: string | null;
  business_hours_end?: string | null;
  timezone?: string | null;
}

export interface BusinessAnalysisResult {
  icp?: {
    industries?: string[];
    company_size?: string | null;
    geography?: string | null;
    business_stage?: string | null;
    common_needs?: string[];
    common_pain_points?: string[];
    reasoning?: string | null;
  };
  buyer_personas?: Array<{
    role?: string;
    responsibilities?: string[];
    pain_points?: string[];
    decision_authority?: string | null;
    preferred_value_message?: string | null;
  }>;
  value_propositions?: Array<{
    customer_problem?: string;
    proposed_value?: string;
    business_outcome?: string;
    supporting_differentiator?: string;
  }>;
  key_differentiators?: Array<{
    differentiator?: string;
    description?: string;
  }>;
  positive_buying_signals?: Array<{
    signal?: string;
    description?: string;
    importance?: string | null;
  }>;
  disqualifying_signals?: Array<{
    signal?: string;
    description?: string;
    severity?: string | null;
  }>;
  customer_pain_points?: Array<{
    pain_point?: string;
    severity?: string | null;
    affected_persona?: string | null;
    business_impact?: string | null;
  }>;
  recommended_discovery_questions?: Array<{
    question?: string;
    target_problem?: string;
    category?: string | null;
  }>;
  target_industries?: string[];
  confidence?: number;
  reasoning?: string;
}

export interface BackendBusiness {
  id: string;
  owner_id: string;
  name: string;
  industry: string | null;
  description: string | null;
  website: string | null;
  location: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  calendly_url?: string | null;
  company_size?: string | null;
  operating_regions?: string[] | null;
  products_services?: BackendBusinessOffering[] | null;
  pricing_model?: string | null;
  ideal_customer?: BackendIdealCustomer | null;
  sales_preferences?: BackendSalesPreferences | null;
  additional_context?: string | null;
  analysis_status: BusinessAnalysisStatus;
  analysis_result?: BusinessAnalysisResult | null;
  analysis_error?: string | null;
  analyzed_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface BusinessCreatePayload {
  name: string;
  industry?: string | null;
  description?: string | null;
  website?: string | null;
  location?: string | null;
  contact_email?: string | null;
  contact_phone?: string | null;
  company_size?: string | null;
  operating_regions?: string[] | null;
  products_services?: BackendBusinessOffering[] | null;
  pricing_model?: string | null;
  ideal_customer?: BackendIdealCustomer | null;
  sales_preferences?: BackendSalesPreferences | null;
  additional_context?: string | null;
}

export interface BusinessAnalysisStatusResponse {
  business_id: string;
  analysis_status: BusinessAnalysisStatus;
  analysis_result?: BusinessAnalysisResult | null;
  analysis_error?: string | null;
  analyzed_at?: string | null;
}

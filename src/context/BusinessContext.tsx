import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { useAuth } from './AuthContext';
import { businessService, ApiRequestError } from '../services/businessService';
import { BackendBusiness, BusinessCreatePayload } from '../types/business';

const DEFAULT_WORKSPACE_BUSINESS_PAYLOAD: BusinessCreatePayload = {
  name: 'Samyak Software',
  industry: 'IT Services & Enterprise Software',
  description:
    'Samyak Software is an enterprise B2B software engineering, AI voice automation, cloud migration, ERP/SharePoint integration, FinTech, Healthcare, and logistics workflow platform helping organizations modernize revenue and operations.',
  website: 'https://samyaksoftware.in',
  location: 'Ahmedabad, Gujarat, India',
  contact_email: 'hello@samyaksoftware.in',
  contact_phone: '+91 79 4000 8000',
  company_size: '51-200',
  operating_regions: ['India', 'North America', 'Europe', 'Middle East', 'APAC', 'Global'],
  pricing_model: 'Subscription + Enterprise Implementation',
  products_services: [
    {
      id: 'samyak-voice-ai',
      name: 'Enterprise AI Voice Sales & Qualification Suite',
      type: 'platform',
      description:
        'Autonomous multilingual voice AI agents across English, Hindi, Gujarati, and Marathi with live PSTN telephony, CRM sync, and automated scheduling.',
      customer_problem: 'High SDR manual dialing overhead, missed inbound/outbound follow-ups, and language barriers.',
      usp: 'Sub-second multilingual voice synthesis with live compliance guardrails and HubSpot/Salesforce bi-directional sync.',
      pricing_model: 'Subscription',
      price_range: '$1,500 - $8,000 / mo',
    },
    {
      id: 'samyak-erp-cloud',
      name: 'Cloud Migration, SharePoint & Enterprise ERP Integration',
      type: 'service',
      description:
        'End-to-end SAP/Oracle ERP modernization, Microsoft SharePoint enterprise migration, healthcare telephony compliance, and warehouse dispatch automation.',
      customer_problem: 'Siloed legacy ERP, logistics, and document systems slowing cross-office operations.',
      usp: 'Zero-downtime enterprise rollout with automated QA and SLA monitoring.',
      pricing_model: 'Enterprise Retainer',
      price_range: '$15,000 - $75,000 / engagement',
    },
  ],
  ideal_customer: {
    company_sizes: ['11-50', '51-200', '201-500', '501-1000', '1000+'],
    industries: [
      'IT Services',
      'B2B SaaS',
      'Logistics & Supply Chain',
      'Healthcare',
      'Financial Services & Fintech',
      'E-Commerce & Retail',
      'Manufacturing',
    ],
    buyer_personas: [
      'Founder & CEO',
      'CTO / CIO',
      'VP of Sales',
      'VP of Operations',
      'Head of Enterprise Systems',
      'Director of Operations',
    ],
    target_regions: ['India', 'North America', 'Europe', 'APAC', 'Global'],
    locations: ['Ahmedabad, India', 'Bangalore, India', 'Mumbai, India', 'Austin, TX', 'Boston, MA', 'Chicago, IL', 'London, UK', 'Global'],
    pain_points: [
      'Legacy ERP & SharePoint fragmentation',
      'Slow manual B2B lead qualification and follow-up cycles',
      'Warehouse & dispatch coordination delays',
      'Lack of multilingual customer outreach across India & global markets',
    ],
    buying_triggers: [
      'Active B2B RFP or cloud modernization tender',
      'Expanding regional sales operations or SDR headcount',
      'Evaluating Voice AI calling or CRM workflow automation',
      'Logistics fleet or healthcare patient dispatch scaling',
    ],
  },
  sales_preferences: {
    tone: 'consultative',
    languages: ['English', 'Hindi', 'Gujarati', 'Marathi'],
    primary_language: 'en-IN',
    calling_preference: 'standard',
    follow_up_preference: 'alternate',
    business_hours_start: '09:00',
    business_hours_end: '19:00',
    timezone: 'Asia/Kolkata',
  },
  additional_context:
    'Default workspace profile covering B2B SaaS, IT Services, SharePoint Implementation, Voice AI Calling, Warehouse Automation & Dispatch, Enterprise ERP Integration, Enterprise Cloud Migration, and Healthcare Telephony Automation.',
};

interface BusinessContextValue {
  businesses: BackendBusiness[];
  activeBusiness: BackendBusiness | null;
  loading: boolean;
  error: string | null;
  setActiveBusinessId: (businessId: string) => void;
  refreshBusinesses: () => Promise<BackendBusiness[]>;
  registerBusiness: (payload: BusinessCreatePayload) => Promise<BackendBusiness>;
  updateBusiness: (businessId: string, payload: BusinessCreatePayload) => Promise<BackendBusiness>;
  retryAnalysis: (businessId: string) => Promise<BackendBusiness>;
}

const BusinessContext = createContext<BusinessContextValue | undefined>(undefined);

const ACTIVE_BUSINESS_KEY_PREFIX = 'vidur_active_business_';

export const BusinessProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user, token, isAuthenticated } = useAuth();
  const [businesses, setBusinesses] = useState<BackendBusiness[]>([]);
  const [activeBusinessId, setActiveBusinessIdState] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const autoProvisionAttemptedRef = useRef<Set<string>>(new Set());

  const storageKey = user?.user_id ? `${ACTIVE_BUSINESS_KEY_PREFIX}${user.user_id}` : null;

  const setActiveBusinessId = useCallback(
    (businessId: string) => {
      setActiveBusinessIdState(businessId);
      if (storageKey) {
        try {
          sessionStorage.setItem(storageKey, businessId);
        } catch {
          // ignore storage errors
        }
      }
    },
    [storageKey]
  );

  const refreshBusinesses = useCallback(async (): Promise<BackendBusiness[]> => {
    if (!isAuthenticated || !token) {
      setBusinesses([]);
      setActiveBusinessIdState(null);
      return [];
    }

    setLoading(true);
    setError(null);
    try {
      let items = await businessService.listBusinesses(token);
      // Automatically provision Samyak Software as the default business if the user
      // enters their workspace without having registered a business yet.
      if (
        items.length === 0 &&
        user?.user_id &&
        !autoProvisionAttemptedRef.current.has(user.user_id)
      ) {
        autoProvisionAttemptedRef.current.add(user.user_id);
        try {
          const defaultBiz = await businessService.createBusiness(
            token,
            DEFAULT_WORKSPACE_BUSINESS_PAYLOAD
          );
          items = [defaultBiz];
        } catch (provErr: unknown) {
          if (provErr instanceof ApiRequestError && provErr.status === 409) {
            items = await businessService.listBusinesses(token);
          }
        }
      }

      setBusinesses(items);
      if (items.length > 0) {
        let preferredId: string | null = null;
        if (storageKey) {
          try {
            preferredId = sessionStorage.getItem(storageKey);
          } catch {
            preferredId = null;
          }
        }
        const stillExists = preferredId && items.some((b) => b.id === preferredId);
        const chosenId = stillExists ? preferredId! : items[0].id;
        setActiveBusinessIdState(chosenId);
        if (storageKey) {
          try {
            sessionStorage.setItem(storageKey, chosenId);
          } catch {
            // ignore
          }
        }
      } else {
        setActiveBusinessIdState(null);
      }
      return items;
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to load businesses.';
      setError(msg);
      return [];
    } finally {
      setLoading(false);
    }
  }, [isAuthenticated, token, storageKey, user?.user_id]);

  useEffect(() => {
    if (isAuthenticated && token) {
      refreshBusinesses();
    } else {
      setBusinesses([]);
      setActiveBusinessIdState(null);
      setError(null);
    }
  }, [isAuthenticated, token, refreshBusinesses]);

  const activeBusiness = useMemo(() => {
    if (businesses.length === 0) return null;
    if (activeBusinessId) {
      const found = businesses.find((b) => b.id === activeBusinessId);
      if (found) return found;
    }
    return businesses[0];
  }, [businesses, activeBusinessId]);

  // Poll analysis status while the active business is analyzing
  useEffect(() => {
    if (!isAuthenticated || !token || !activeBusiness) return;
    if (activeBusiness.analysis_status !== 'analyzing') return;

    let cancelled = false;
    const poll = async () => {
      try {
        const statusData = await businessService.getAnalysisStatus(token, activeBusiness.id);
        if (cancelled) return;
        setBusinesses((prev) =>
          prev.map((b) =>
            b.id === activeBusiness.id
              ? {
                  ...b,
                  analysis_status: statusData.analysis_status,
                  analysis_result: statusData.analysis_result ?? b.analysis_result,
                  analysis_error: statusData.analysis_error ?? null,
                  analyzed_at: statusData.analyzed_at ?? b.analyzed_at,
                }
              : b
          )
        );
      } catch {
        // Ignore transient polling failures
      }
    };

    const intervalId = window.setInterval(poll, 2500);
    return () => {
      cancelled = true;
      window.clearInterval(intervalId);
    };
  }, [isAuthenticated, token, activeBusiness]);

  const registerBusiness = useCallback(
    async (payload: BusinessCreatePayload): Promise<BackendBusiness> => {
      if (!token) {
        throw new Error('Authentication required to register a business.');
      }
      const created = await businessService.createBusiness(token, payload);
      setBusinesses((prev) => [created, ...prev.filter((b) => b.id !== created.id)]);
      setActiveBusinessId(created.id);
      return created;
    },
    [token, setActiveBusinessId]
  );

  const updateBusiness = useCallback(
    async (businessId: string, payload: BusinessCreatePayload): Promise<BackendBusiness> => {
      if (!token) {
        throw new Error('Authentication required to update a business.');
      }
      const updated = await businessService.updateBusiness(token, businessId, payload, true);
      setBusinesses((prev) => prev.map((b) => (b.id === businessId ? updated : b)));
      setActiveBusinessId(updated.id);
      return updated;
    },
    [token, setActiveBusinessId]
  );

  const retryAnalysis = useCallback(
    async (businessId: string): Promise<BackendBusiness> => {
      if (!token) {
        throw new Error('Authentication required.');
      }
      const updated = await businessService.retryAnalysis(token, businessId);
      setBusinesses((prev) => prev.map((b) => (b.id === businessId ? updated : b)));
      return updated;
    },
    [token]
  );

  return (
    <BusinessContext.Provider
      value={{
        businesses,
        activeBusiness,
        loading,
        error,
        setActiveBusinessId,
        refreshBusinesses,
        registerBusiness,
        updateBusiness,
        retryAnalysis,
      }}
    >
      {children}
    </BusinessContext.Provider>
  );
};

export function useBusiness(): BusinessContextValue {
  const ctx = useContext(BusinessContext);
  if (!ctx) {
    throw new Error('useBusiness must be used within a <BusinessProvider>');
  }
  return ctx;
}

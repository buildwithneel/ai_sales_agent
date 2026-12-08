import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { useAuth } from './AuthContext';
import { businessService } from '../services/businessService';
import { BackendBusiness, BusinessCreatePayload } from '../types/business';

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
      const items = await businessService.listBusinesses(token);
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
  }, [isAuthenticated, token, storageKey]);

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

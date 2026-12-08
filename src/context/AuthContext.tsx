import React, { createContext, useContext, useState, useEffect, useCallback, useMemo } from 'react';
import { setServiceToken } from '../services/authTokenStore';

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface AuthUser {
  user_id: string;
  email: string;
  role: 'admin' | 'sales_rep' | string;
  full_name: string | null;
  must_change_password?: boolean;
}

interface AuthContextValue {
  user: AuthUser | null;
  token: string | null;
  isAdmin: boolean;
  isAuthenticated: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, fullName?: string) => Promise<void>;
  changePassword: (newPassword: string, oldPassword?: string) => Promise<void>;
  logout: () => void;
  loading: boolean;
}

// ---------------------------------------------------------------------------
// Context
// ---------------------------------------------------------------------------

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

const TOKEN_KEY = 'vidur_auth_token';
const USER_KEY = 'vidur_auth_user';
const API_BASE = (import.meta.env.VITE_API_URL as string) || 'http://localhost:8000';

// ---------------------------------------------------------------------------
// Provider
// ---------------------------------------------------------------------------

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  // ── sessionStorage persistence ──
  // Survives page refreshes within the same tab.
  // Cleared automatically when the browser window/tab is closed.
  const [token, setToken] = useState<string | null>(() => {
    const saved = sessionStorage.getItem(TOKEN_KEY);
    if (saved) setServiceToken(saved);
    return saved;
  });
  const [user, setUser] = useState<AuthUser | null>(() => {
    try {
      const raw = sessionStorage.getItem(USER_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  });
  const [loading, setLoading] = useState(false);

  const isAdmin = user?.role === 'admin';
  const isAuthenticated = !!token && !!user;

  // Sync token and user to sessionStorage on every change
  useEffect(() => {
    if (token) {
      sessionStorage.setItem(TOKEN_KEY, token);
      setServiceToken(token);
    } else {
      sessionStorage.removeItem(TOKEN_KEY);
      setServiceToken(null);
    }
  }, [token]);

  useEffect(() => {
    if (user) {
      sessionStorage.setItem(USER_KEY, JSON.stringify(user));
    } else {
      sessionStorage.removeItem(USER_KEY);
    }
  }, [user]);

  // Sync service token & validate persisted session against backend on initial load
  useEffect(() => {
    if (!token) return;
    setServiceToken(token);
    const controller = new AbortController();
    fetch(`${API_BASE}/api/auth/me`, {
      headers: { Authorization: `Bearer ${token}` },
      signal: controller.signal,
    })
      .then((res) => {
        if (res.status === 401 || res.status === 403) {
          throw new Error('Session expired');
        }
        return res.ok ? res.json() : null;
      })
      .then((me) => {
        if (!controller.signal.aborted && me && me.user_id) {
          setUser({
            user_id: me.user_id,
            email: me.email,
            role: me.role,
            full_name: me.full_name ?? null,
            must_change_password: !!me.must_change_password,
          });
        }
      })
      .catch((err) => {
        if (controller.signal.aborted || (err instanceof DOMException && err.name === 'AbortError')) {
          return;
        }
        // Only invalidate persisted session on explicit auth failure (401/403), not temporary offline/network outages
        if (err instanceof Error && err.message === 'Session expired') {
          setToken(null);
          setUser(null);
          setServiceToken(null);
        }
      });
    return () => {
      controller.abort();
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const login = useCallback(async (email: string, password: string): Promise<void> => {
    setLoading(true);
    try {
      const response = await fetch(`${API_BASE}/api/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password }),
      });

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({ detail: 'Authentication failed.' }));
        const detail = errorData.detail ?? 'Authentication failed.';
        // Attach status for lockout detection
        const err = new Error(detail) as Error & { status: number };
        err.status = response.status;
        throw err;
      }

      const data = await response.json();
      const newToken = data.access_token;
      setServiceToken(newToken);
      setToken(newToken);
      setUser({
        user_id: data.user_id,
        email: data.email,
        role: data.role,
        full_name: data.full_name ?? null,
        must_change_password: !!data.must_change_password,
      });
    } finally {
      setLoading(false);
    }
  }, []);

  const register = useCallback(async (email: string, password: string, fullName?: string): Promise<void> => {
    setLoading(true);
    try {
      const response = await fetch(`${API_BASE}/api/auth/register`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          email,
          password,
          full_name: fullName?.trim() || undefined,
        }),
      });

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({ detail: 'Registration failed.' }));
        let detail = 'Registration failed.';
        if (typeof errorData.detail === 'string') {
          detail = errorData.detail;
        } else if (Array.isArray(errorData.detail) && errorData.detail.length > 0) {
          detail = errorData.detail[0]?.msg || detail;
        }
        const err = new Error(detail) as Error & { status: number };
        err.status = response.status;
        throw err;
      }

      const data = await response.json();
      const newToken = data.access_token;
      setServiceToken(newToken);
      setToken(newToken);
      setUser({
        user_id: data.user_id,
        email: data.email,
        role: data.role,
        full_name: data.full_name ?? null,
        must_change_password: !!data.must_change_password,
      });
    } finally {
      setLoading(false);
    }
  }, []);

  const changePassword = useCallback(async (newPassword: string, oldPassword?: string): Promise<void> => {
    setLoading(true);
    try {
      const response = await fetch(`${API_BASE}/api/auth/change-password`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({
          new_password: newPassword,
          old_password: oldPassword,
        }),
      });

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({ detail: 'Failed to update password.' }));
        throw new Error(errorData.detail ?? 'Failed to update password.');
      }

      const data = await response.json().catch(() => null);
      if (data?.access_token) {
        setServiceToken(data.access_token);
        setToken(data.access_token);
      }
      setUser((prev) => (prev ? { ...prev, must_change_password: false } : null));
    } finally {
      setLoading(false);
    }
  }, [token]);

  const logout = useCallback(() => {
    const activeToken = sessionStorage.getItem(TOKEN_KEY) || token;
    if (activeToken) {
      fetch(`${API_BASE}/api/auth/logout`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${activeToken}` },
        keepalive: true,
      }).catch(() => {});
    }
    setToken(null);
    setUser(null);
    setServiceToken(null);
    sessionStorage.removeItem(TOKEN_KEY);
    sessionStorage.removeItem(USER_KEY);
  }, [token]);

  const value = useMemo<AuthContextValue>(
    () => ({ user, token, isAdmin, isAuthenticated, login, register, changePassword, logout, loading }),
    [user, token, isAdmin, isAuthenticated, login, register, changePassword, logout, loading]
  );

  return (
    <AuthContext.Provider value={value}>
      {children}
    </AuthContext.Provider>
  );
};

// ---------------------------------------------------------------------------
// Hook
// ---------------------------------------------------------------------------

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used within an <AuthProvider>');
  }
  return ctx;
}

import {
  BackendBusiness,
  BusinessAnalysisStatusResponse,
  BusinessCreatePayload,
} from '../types/business';

const API_BASE = (import.meta.env.VITE_API_URL as string) || 'http://localhost:8000';

export class ApiRequestError extends Error {
  status: number;
  detail: unknown;

  constructor(message: string, status: number, detail?: unknown) {
    super(message);
    this.name = 'ApiRequestError';
    this.status = status;
    this.detail = detail;
  }
}

function buildHeaders(token: string | null, withJson = true): HeadersInit {
  const headers: Record<string, string> = {};
  if (withJson) {
    headers['Content-Type'] = 'application/json';
  }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  return headers;
}

async function parseErrorResponse(res: Response, fallback: string): Promise<ApiRequestError> {
  let detail: unknown = fallback;
  let message = fallback;
  try {
    const body = await res.json();
    detail = body?.detail ?? body;
    if (typeof body?.detail === 'string') {
      message = body.detail;
    } else if (Array.isArray(body?.detail) && body.detail.length > 0) {
      const first = body.detail[0];
      const field = Array.isArray(first?.loc) ? first.loc[first.loc.length - 1] : '';
      const msg = first?.msg || fallback;
      message = field ? `${String(field)}: ${String(msg)}` : String(msg);
    }
  } catch {
    // keep fallback
  }
  return new ApiRequestError(message, res.status, detail);
}

export const businessService = {
  async listBusinesses(
    token: string | null,
    options?: { signal?: AbortSignal }
  ): Promise<BackendBusiness[]> {
    const res = await fetch(`${API_BASE}/api/businesses?page=1&page_size=50`, {
      headers: buildHeaders(token, false),
      signal: options?.signal,
    });
    if (!res.ok) {
      throw await parseErrorResponse(res, 'Failed to load businesses.');
    }
    const data = await res.json();
    return Array.isArray(data?.items) ? data.items : [];
  },

  async createBusiness(
    token: string | null,
    payload: BusinessCreatePayload
  ): Promise<BackendBusiness> {
    const res = await fetch(`${API_BASE}/api/businesses`, {
      method: 'POST',
      headers: buildHeaders(token, true),
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      throw await parseErrorResponse(res, 'Failed to register business.');
    }
    return res.json();
  },

  async updateBusiness(
    token: string | null,
    businessId: string,
    payload: BusinessCreatePayload,
    reanalyze = true
  ): Promise<BackendBusiness> {
    const res = await fetch(
      `${API_BASE}/api/businesses/${encodeURIComponent(businessId)}?reanalyze=${reanalyze ? 'true' : 'false'}`,
      {
        method: 'PUT',
        headers: buildHeaders(token, true),
        body: JSON.stringify(payload),
      }
    );
    if (!res.ok) {
      throw await parseErrorResponse(res, 'Failed to update business.');
    }
    return res.json();
  },

  async getBusiness(token: string | null, businessId: string): Promise<BackendBusiness> {
    const res = await fetch(`${API_BASE}/api/businesses/${encodeURIComponent(businessId)}`, {
      headers: buildHeaders(token, false),
    });
    if (!res.ok) {
      throw await parseErrorResponse(res, 'Failed to load business.');
    }
    return res.json();
  },

  async getAnalysisStatus(
    token: string | null,
    businessId: string,
    options?: { signal?: AbortSignal }
  ): Promise<BusinessAnalysisStatusResponse> {
    const res = await fetch(
      `${API_BASE}/api/businesses/${encodeURIComponent(businessId)}/analysis`,
      {
        headers: buildHeaders(token, false),
        signal: options?.signal,
      }
    );
    if (!res.ok) {
      throw await parseErrorResponse(res, 'Failed to fetch AI analysis status.');
    }
    return res.json();
  },

  async retryAnalysis(token: string | null, businessId: string): Promise<BackendBusiness> {
    const res = await fetch(
      `${API_BASE}/api/businesses/${encodeURIComponent(businessId)}/analyze`,
      {
        method: 'POST',
        headers: buildHeaders(token, false),
      }
    );
    if (!res.ok) {
      throw await parseErrorResponse(res, 'Failed to retry AI analysis.');
    }
    return res.json();
  },
};

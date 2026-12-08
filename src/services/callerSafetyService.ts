import {
  CallerBlocklistEntry,
  CallerSafetySettings,
  CallerSafetySettingsUpdatePayload,
  CallerSafetyStatistics,
  CallerViolation,
  PaginatedResult,
} from '../types/callerSafety';

const API_BASE = ((import.meta.env.VITE_API_URL as string) || 'http://localhost:8000').replace(/\/+$/, '');

export class ApiHttpError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function requestJson<T>(
  path: string,
  token: string,
  options: RequestInit = {}
): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`,
      ...(options.headers || {}),
    },
  });

  if (!res.ok) {
    const errBody = await res.json().catch(() => ({}));
    let detail = `Request failed (${res.status})`;
    if (typeof errBody.detail === 'string') {
      detail = errBody.detail;
    } else if (Array.isArray(errBody.detail)) {
      detail = errBody.detail.map((e: { msg?: string }) => e.msg || JSON.stringify(e)).join('; ');
    }
    throw new ApiHttpError(detail, res.status);
  }

  return res.json();
}

function buildQuery(params: Record<string, string | number | undefined | null>): string {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') {
      sp.set(k, String(v));
    }
  });
  const q = sp.toString();
  return q ? `?${q}` : '';
}

export const callerSafetyService = {
  getSettings(token: string, businessId?: string): Promise<CallerSafetySettings> {
    return requestJson(`/api/caller-safety/settings${buildQuery({ business_id: businessId })}`, token);
  },

  updateSettings(
    token: string,
    payload: CallerSafetySettingsUpdatePayload,
    businessId?: string
  ): Promise<CallerSafetySettings> {
    return requestJson(`/api/caller-safety/settings${buildQuery({ business_id: businessId })}`, token, {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  },

  listViolations(
    token: string,
    params: {
      businessId?: string;
      incidentType?: string;
      speaker?: string;
      language?: string;
      severity?: string;
      reviewStatus?: string;
      dateFrom?: string;
      dateTo?: string;
      search?: string;
      page?: number;
      pageSize?: number;
    } = {}
  ): Promise<PaginatedResult<CallerViolation>> {
    const q = buildQuery({
      business_id: params.businessId,
      incident_type: params.incidentType,
      speaker: params.speaker,
      language: params.language,
      severity: params.severity,
      review_status: params.reviewStatus,
      date_from: params.dateFrom,
      date_to: params.dateTo,
      search: params.search,
      page: params.page ?? 1,
      page_size: params.pageSize ?? 15,
    });
    return requestJson(`/api/caller-safety/violations${q}`, token);
  },

  getViolation(token: string, violationId: string, businessId?: string): Promise<CallerViolation> {
    return requestJson(
      `/api/caller-safety/violations/${violationId}${buildQuery({ business_id: businessId })}`,
      token
    );
  },

  reviewViolation(
    token: string,
    violationId: string,
    decision: 'confirmed' | 'dismissed',
    reviewReason: string,
    businessId?: string
  ): Promise<CallerViolation> {
    return requestJson(
      `/api/caller-safety/violations/${violationId}/review${buildQuery({ business_id: businessId })}`,
      token,
      {
        method: 'POST',
        body: JSON.stringify({ decision, review_reason: reviewReason }),
      }
    );
  },

  listBlocklist(
    token: string,
    params: {
      businessId?: string;
      status?: string;
      search?: string;
      page?: number;
      pageSize?: number;
    } = {}
  ): Promise<PaginatedResult<CallerBlocklistEntry>> {
    const q = buildQuery({
      business_id: params.businessId,
      status: params.status ?? 'all',
      search: params.search,
      page: params.page ?? 1,
      page_size: params.pageSize ?? 15,
    });
    return requestJson(`/api/caller-safety/blocklist${q}`, token);
  },

  createManualBlock(
    token: string,
    payload: {
      caller_phone: string;
      block_type: 'temporary' | 'permanent';
      duration_hours?: number;
      reason: string;
    },
    businessId?: string
  ): Promise<CallerBlocklistEntry> {
    return requestJson(
      `/api/caller-safety/blocklist${buildQuery({ business_id: businessId })}`,
      token,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    );
  },

  revokeBlock(
    token: string,
    blockId: string,
    revokeReason: string,
    businessId?: string
  ): Promise<CallerBlocklistEntry> {
    return requestJson(
      `/api/caller-safety/blocklist/${blockId}/revoke${buildQuery({ business_id: businessId })}`,
      token,
      {
        method: 'POST',
        body: JSON.stringify({ revoke_reason: revokeReason }),
      }
    );
  },

  getStatistics(token: string, businessId?: string): Promise<CallerSafetyStatistics> {
    return requestJson(`/api/caller-safety/statistics${buildQuery({ business_id: businessId })}`, token);
  },
};

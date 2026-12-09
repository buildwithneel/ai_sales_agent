import { DiscoveredLead } from '../types/leads';
import { getApiBaseUrl } from '../utils/apiUrl';

const API_BASE_URL = getApiBaseUrl();

export interface DiscoverLeadsParams {
  query?: string;
  limit?: number;
}

export class LeadDiscoveryService {
  private baseUrl: string;

  constructor(baseUrl: string = API_BASE_URL) {
    this.baseUrl = baseUrl;
  }

  /**
   * Discover leads by calling the backend which searches DuckDuckGo, company websites, etc.
   * No client-side mock fallback — if backend is unreachable or fails, throw so UI displays error state.
   */
  async discoverLeads(
    params: DiscoverLeadsParams = {},
    signal?: AbortSignal
  ): Promise<DiscoveredLead[]> {
    const query = params.query || '';
    const limit = params.limit || 6;

    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    try {
      const token = sessionStorage.getItem('vidur_auth_token');
      if (token) headers['Authorization'] = `Bearer ${token}`;
    } catch {
      // ignore sessionStorage error
    }

    // Try primary endpoint
    try {
      const response = await fetch(`${this.baseUrl}/api/leads/discover`, {
        method: 'POST',
        headers,
        body: JSON.stringify({ query, limit }),
        signal,
      });

      if (response.ok) {
        const data = await response.json();
        return data.leads || [];
      }
    } catch (err) {
      if (signal?.aborted || (err instanceof DOMException && err.name === 'AbortError')) {
        throw err;
      }
      console.warn('[LeadDiscovery] Primary endpoint failed:', err);
    }

    if (signal?.aborted) {
      throw new DOMException('Aborted', 'AbortError');
    }

    // Try alternate endpoint
    try {
      const altResponse = await fetch(`${this.baseUrl}/api/discover-leads`, {
        method: 'POST',
        headers,
        body: JSON.stringify({ query, limit }),
        signal,
      });

      if (altResponse.ok) {
        const altData = await altResponse.json();
        return altData.leads || [];
      }
    } catch (err) {
      if (signal?.aborted || (err instanceof DOMException && err.name === 'AbortError')) {
        throw err;
      }
      console.warn('[LeadDiscovery] Alternate endpoint failed:', err);
    }

    // No client-side fallback — throw so the UI shows the error state
    throw new Error(
      'Lead discovery backend is not reachable. Please ensure the backend server is running on ' + this.baseUrl
    );
  }
}

export const leadDiscoveryService = new LeadDiscoveryService();
export default leadDiscoveryService;

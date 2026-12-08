// In-memory auth token store shared between AuthContext and API services.
// Kept dependency-free so AuthContext does not pull workspace services or mock data into the entry bundle.
let _memToken: string | null = null;

export function setServiceToken(token: string | null): void {
  _memToken = token;
}

export function getServiceToken(): string | null {
  return _memToken;
}

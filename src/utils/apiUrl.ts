export function getApiBaseUrl(): string {
  const raw = (import.meta.env.VITE_API_URL as string | undefined)?.trim();
  return (raw || 'http://localhost:8000').replace(/\/+$/, '');
}

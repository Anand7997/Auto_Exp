const normalizeBaseUrl = (value: string | undefined): string => {
  if (!value) {
    return '';
  }

  return value.trim().replace(/\/+$/, '');
};

export const API_BASE_URL = normalizeBaseUrl(import.meta.env.VITE_API_BASE_URL);

export const buildApiUrl = (endpoint: string): string => {
  if (/^https?:\/\//i.test(endpoint)) {
    return endpoint;
  }

  if (!API_BASE_URL) {
    return endpoint;
  }

  const normalizedEndpoint = endpoint.startsWith('/') ? endpoint : `/${endpoint}`;
  return `${API_BASE_URL}${normalizedEndpoint}`;
};

export default {
  BASE_URL: API_BASE_URL,
  buildUrl: buildApiUrl,
};

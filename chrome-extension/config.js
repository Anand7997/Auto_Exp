// Chrome extension API configuration
const DEFAULT_API_BASE_URL = 'http://localhost:5000';
const API_BASE_URL_STORAGE_KEY = 'qfast_extension_api_base_url';

function normalizeBaseUrl(value) {
  if (!value || typeof value !== 'string') {
    return '';
  }

  return value.trim().replace(/\/+$/, '');
}

async function getConfiguredApiBaseUrl() {
  const runtimeOverride = normalizeBaseUrl(globalThis.QFAST_API_BASE_URL);
  if (runtimeOverride) {
    return runtimeOverride;
  }

  if (globalThis.chrome?.storage?.local) {
    const stored = await chrome.storage.local.get([API_BASE_URL_STORAGE_KEY]);
    const storedBaseUrl = normalizeBaseUrl(stored[API_BASE_URL_STORAGE_KEY]);
    if (storedBaseUrl) {
      return storedBaseUrl;
    }
  }

  return DEFAULT_API_BASE_URL;
}

async function setConfiguredApiBaseUrl(value) {
  const normalizedBaseUrl = normalizeBaseUrl(value) || DEFAULT_API_BASE_URL;
  if (globalThis.chrome?.storage?.local) {
    await chrome.storage.local.set({ [API_BASE_URL_STORAGE_KEY]: normalizedBaseUrl });
  }
  return normalizedBaseUrl;
}

async function getApiUrl(path) {
  if (/^https?:\/\//i.test(path)) {
    return path;
  }

  const baseUrl = await getConfiguredApiBaseUrl();
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  return `${baseUrl}${normalizedPath}`;
}

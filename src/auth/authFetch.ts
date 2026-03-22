type AuthHandlers = {
  getAccessToken: () => string | null;
  getRefreshToken: () => string | null;
  refreshSession: () => Promise<string | null>;
  onAuthFailure: () => void;
};

let originalFetch: typeof window.fetch | null = null;
let handlers: AuthHandlers | null = null;
let refreshPromise: Promise<string | null> | null = null;

export const getRawFetch = (): typeof window.fetch => {
  if (!originalFetch) {
    originalFetch = window.fetch.bind(window);
  }
  return originalFetch;
};

export const installAuthFetch = (nextHandlers: AuthHandlers): void => {
  handlers = nextHandlers;

  if (originalFetch) {
    return;
  }

  originalFetch = window.fetch.bind(window);
  window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const activeHandlers = handlers;
    const rawFetch = getRawFetch();
    const requestInit: RequestInit = { ...(init ?? {}) };
    const headers = new Headers(requestInit.headers ?? {});
    const skipRefresh = headers.get('X-Skip-Auth-Refresh') === 'true';

    if (activeHandlers) {
      const token = activeHandlers.getAccessToken();
      if (token && !headers.has('Authorization')) {
        headers.set('Authorization', `Bearer ${token}`);
      }
    }

    requestInit.headers = headers;
    const response = await rawFetch(input, requestInit);

    if (response.status !== 401 || skipRefresh || !activeHandlers) {
      return response;
    }

    const refreshToken = activeHandlers.getRefreshToken();
    if (!refreshToken) {
      activeHandlers.onAuthFailure();
      return response;
    }

    if (!refreshPromise) {
      refreshPromise = activeHandlers.refreshSession().finally(() => {
        refreshPromise = null;
      });
    }

    const nextAccessToken = await refreshPromise;
    if (!nextAccessToken) {
      activeHandlers.onAuthFailure();
      return response;
    }

    const retryHeaders = new Headers(init?.headers ?? {});
    retryHeaders.set('Authorization', `Bearer ${nextAccessToken}`);
    if (retryHeaders.has('X-Skip-Auth-Refresh')) {
      retryHeaders.delete('X-Skip-Auth-Refresh');
    }

    return rawFetch(input, {
      ...(init ?? {}),
      headers: retryHeaders,
    });
  };
};

import { getAccessToken } from '@/auth/session';
import { buildApiUrl } from '@/config/api';

export const getAuthenticatedAllureOpenUrl = (): string => {
  const accessToken = getAccessToken();
  if (!accessToken) {
    throw new Error('Authentication required');
  }

  const url = new URL(buildApiUrl('/api/allure/open'), window.location.origin);
  url.searchParams.set('access_token', accessToken);
  return url.toString();
};

export const openAuthenticatedAllureReport = (): void => {
  window.open(getAuthenticatedAllureOpenUrl(), '_blank');
};

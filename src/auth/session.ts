export interface AuthUser {
  id: number;
  username: string;
  email: string;
  status?: string;
  role?: string | null;
  last_login?: string | null;
}

export interface AuthSession {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  permissions: string[];
  user: AuthUser;
}

const SESSION_KEY = 'qfast_session';

export const getStoredSession = (): AuthSession | null => {
  const raw = localStorage.getItem(SESSION_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as AuthSession;
  } catch (error) {
    console.error('Failed to parse stored session', error);
    localStorage.removeItem(SESSION_KEY);
    return null;
  }
};

export const storeSession = (session: AuthSession): void => {
  localStorage.setItem(SESSION_KEY, JSON.stringify(session));
};

export const clearSession = (): void => {
  localStorage.removeItem(SESSION_KEY);
  // Clean up legacy keys left by prior versions
  localStorage.removeItem('qfast_user');
  localStorage.removeItem('userEmail');
};

export const getAccessToken = (): string | null => getStoredSession()?.access_token ?? null;

export const getRefreshToken = (): string | null => getStoredSession()?.refresh_token ?? null;

export const getStoredPermissions = (): string[] => getStoredSession()?.permissions ?? [];

export const getStoredUser = (): AuthUser | null => getStoredSession()?.user ?? null;

export const getStoredUserEmail = (): string | null => getStoredUser()?.email ?? null;

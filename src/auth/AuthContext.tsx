import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { buildApiUrl } from '@/config/api';
import { getRawFetch, installAuthFetch } from '@/auth/authFetch';
import {
  AuthSession,
  AuthUser,
  clearSession,
  getAccessToken,
  getRefreshToken,
  getStoredPermissions,
  getStoredSession,
  storeSession,
} from '@/auth/session';
import { fetchBootstrapConfig } from '@/config/bootstrap';
import { AuthContext, AuthContextValue } from '@/auth/context';

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<AuthUser | null>(getStoredSession()?.user ?? null);
  const [permissions, setPermissions] = useState<string[]>(getStoredPermissions());
  const [isAuthenticated, setIsAuthenticated] = useState(Boolean(getAccessToken()));
  const [isLoading, setIsLoading] = useState(true);

  const clearAuthState = useCallback(() => {
    clearSession();
    setUser(null);
    setPermissions([]);
    setIsAuthenticated(false);
  }, []);

  const completeLogin = useCallback((session: AuthSession) => {
    storeSession(session);
    setUser(session.user);
    setPermissions(session.permissions ?? []);
    setIsAuthenticated(true);
  }, []);

  const refreshSession = useCallback(async (): Promise<string | null> => {
    const refreshToken = getRefreshToken();
    if (!refreshToken) {
      clearAuthState();
      return null;
    }

    try {
      const response = await getRawFetch()(buildApiUrl('/api/auth/refresh'), {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });

      if (!response.ok) {
        clearAuthState();
        return null;
      }

      const payload = (await response.json()) as AuthSession;
      completeLogin(payload);
      return payload.access_token;
    } catch (error) {
      console.error('Session refresh failed', error);
      clearAuthState();
      return null;
    }
  }, [clearAuthState, completeLogin]);

  const logout = useCallback(async () => {
    const refreshToken = getRefreshToken();
    try {
      if (refreshToken) {
        await getRawFetch()(buildApiUrl('/api/auth/logout'), {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({ refresh_token: refreshToken }),
        });
      }
    } catch (error) {
      console.error('Logout request failed', error);
    } finally {
      clearAuthState();
    }
  }, [clearAuthState]);

  useEffect(() => {
    installAuthFetch({
      getAccessToken,
      getRefreshToken,
      refreshSession,
      onAuthFailure: clearAuthState,
    });
  }, [clearAuthState, refreshSession]);

  useEffect(() => {
    const initializeSession = async () => {
      // Fetch runtime config from backend (non-blocking on failure)
      await fetchBootstrapConfig();

      const session = getStoredSession();
      if (!session?.access_token) {
        setIsLoading(false);
        return;
      }

      try {
        const response = await getRawFetch()(buildApiUrl('/api/auth/me'), {
          headers: {
            Authorization: `Bearer ${session.access_token}`,
          },
        });

        if (response.ok) {
          const payload = await response.json();
          completeLogin({
            ...session,
            user: payload.user,
            permissions: payload.permissions ?? [],
          });
        } else if (response.status === 401) {
          const nextAccessToken = await refreshSession();
          if (!nextAccessToken) {
            clearAuthState();
          }
        } else {
          clearAuthState();
        }
      } catch (error) {
        console.error('Failed to bootstrap auth session', error);
        clearAuthState();
      } finally {
        setIsLoading(false);
      }
    };

    initializeSession();
  }, [clearAuthState, completeLogin, refreshSession]);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      permissions,
      isAuthenticated,
      isLoading,
      completeLogin,
      logout,
      refreshSession,
      hasPermission: (permission: string) => user?.role === 'Admin' || permissions.includes(permission),
    }),
    [user, permissions, isAuthenticated, isLoading, completeLogin, logout, refreshSession]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
};

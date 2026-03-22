import { useEffect, useState } from 'react';
import { useAuth } from '@/auth/useAuth';
import { getStoredSession } from '@/auth/session';

interface AuthorizationResult {
  authorized: boolean;
  loading: boolean;
  error: string | null;
}

export const useAuthorization = (functionName: string): AuthorizationResult => {
  const { hasPermission, isAuthenticated, isLoading } = useAuth();
  const [authorized, setAuthorized] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const getErrorMessage = (err: unknown): string => {
    return err instanceof Error ? err.message : 'Authorization check failed';
  };

  useEffect(() => {
    if (!functionName) {
      setAuthorized(false);
      setLoading(false);
      return;
    }

    if (isLoading) {
      setLoading(true);
      return;
    }

    try {
      setError(null);
      setAuthorized(isAuthenticated && hasPermission(functionName));
    } catch (err: unknown) {
      setError(getErrorMessage(err));
      setAuthorized(false);
    } finally {
      setLoading(false);
    }
  }, [functionName, hasPermission, isAuthenticated, isLoading]);

  return { authorized, loading, error };
};

export const checkAuthorization = async (functionName: string): Promise<boolean> => {
  try {
    const session = getStoredSession();
    if (!session?.access_token) {
      return false;
    }

    return session.user.role === 'Admin' || (session.permissions ?? []).includes(functionName);
  } catch (err: unknown) {
    console.error('Authorization check failed:', err);
    return false;
  }
};

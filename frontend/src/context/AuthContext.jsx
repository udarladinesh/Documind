import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  clearStoredToken,
  getStoredToken,
  setStoredToken,
  setUnauthorizedHandler,
} from '../services/apiClient';
import {
  fetchCurrentUser,
  loginUser,
  registerUser,
} from '../services/authService';
import { AuthContext } from './authContextObject';

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [isLoading, setIsLoading] = useState(() => Boolean(getStoredToken()));
  const [authError, setAuthError] = useState(null);

  const logout = useCallback((reason = null) => {
    clearStoredToken();
    setUser(null);
    setAuthError(reason);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      logout('Your session has expired. Please sign in again.');
    });
    return () => setUnauthorizedHandler(null);
  }, [logout]);

  const refreshProfile = useCallback(async () => {
    const token = getStoredToken();
    if (!token) {
      setUser(null);
      setIsLoading(false);
      return null;
    }

    try {
      const profile = await fetchCurrentUser();
      setUser(profile);
      setAuthError(null);
      return profile;
    } catch {
      clearStoredToken();
      setUser(null);
      return null;
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    const token = getStoredToken();
    if (!token) return undefined;

    fetchCurrentUser()
      .then((profile) => {
        if (!active) return;
        setUser(profile);
        setAuthError(null);
      })
      .catch(() => {
        if (!active) return;
        clearStoredToken();
        setUser(null);
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  const login = useCallback(async ({ email, password }) => {
    setAuthError(null);
    const tokenResponse = await loginUser({ email, password });
    setStoredToken(tokenResponse.access_token);
    const profile = await fetchCurrentUser();
    setUser(profile);
    return profile;
  }, []);

  const register = useCallback(async ({ name, email, password }) => {
    setAuthError(null);
    await registerUser({ name, email, password });
    const tokenResponse = await loginUser({ email, password });
    setStoredToken(tokenResponse.access_token);
    const profile = await fetchCurrentUser();
    setUser(profile);
    return profile;
  }, []);

  const value = useMemo(
    () => ({
      user,
      isAuthenticated: Boolean(user),
      isLoading,
      authError,
      clearAuthError: () => setAuthError(null),
      login,
      register,
      logout,
      refreshProfile,
    }),
    [user, isLoading, authError, login, register, logout, refreshProfile],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

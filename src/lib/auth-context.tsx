import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';

import { api, refreshSession } from './api';
import {
  clearTokens,
  getAccessToken,
  getRefreshToken,
  setTokens,
  subscribeAuthChange,
} from './auth';
import { clearPushTokenWithBackend } from './notifications';

type AuthContextValue = {
  token: string | null;
  signIn: (access: string, refresh: string) => void;
  signOut: () => void;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => getAccessToken());

  useEffect(() => {
    const unsub = subscribeAuthChange((next) => {
      setToken(next);
    });

    // Silently refresh a persisted session on launch so expired access tokens
    // rotate seamlessly, while keeping offline BLE access intact if there's no internet.
    if (getRefreshToken()) {
      void refreshSession().then((status) => {
        if (status === 'invalid') {
          clearTokens();
        }
      });
    }

    return unsub;
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      token,
      signIn: (access: string, refresh: string) => {
        setTokens(access, refresh);
      },
      signOut: () => {
        const refresh = getRefreshToken();
        void Promise.allSettled([
          clearPushTokenWithBackend(),
          refresh ? api.logout(refresh) : Promise.resolve(),
        ]).finally(() => {
          clearTokens();
        });
      },
    }),
    [token]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within an AuthProvider');
  return ctx;
}

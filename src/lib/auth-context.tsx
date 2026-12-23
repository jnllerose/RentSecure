import {
  createContext,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from 'react';

import { clearTokens, getAccessToken, setTokens } from './auth';
import { clearPushTokenWithBackend } from './notifications';

type AuthContextValue = {
  token: string | null;
  signIn: (access: string, refresh: string) => void;
  signOut: () => void;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(getAccessToken());

  const value = useMemo<AuthContextValue>(
    () => ({
      token,
      signIn: (access: string, refresh: string) => {
        setTokens(access, refresh);
        setToken(access);
      },
      signOut: () => {
        void clearPushTokenWithBackend().finally(() => {
          clearTokens();
          setToken(null);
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

import * as SQLite from 'expo-sqlite';
import { Platform } from 'react-native';

const WEB_STORAGE_KEY = 'rentsecure_auth_session';

let accessToken: string | null = null;
let refreshToken: string | null = null;
let hydrated = false;
let dbInstance: SQLite.SQLiteDatabase | null = null;

type AuthListener = (token: string | null) => void;
const listeners = new Set<AuthListener>();

function notifyListeners(): void {
  for (const fn of listeners) {
    try {
      fn(accessToken);
    } catch {}
  }
}

function getDb(): SQLite.SQLiteDatabase | null {
  if (Platform.OS === 'web') return null;
  if (!dbInstance) {
    dbInstance = SQLite.openDatabaseSync('rentsecure_auth.db');
    dbInstance.execSync(
      'CREATE TABLE IF NOT EXISTS auth_session (id INTEGER PRIMARY KEY CHECK (id = 1), access_token TEXT NOT NULL, refresh_token TEXT NOT NULL)'
    );
  }
  return dbInstance;
}

function hydrate(): void {
  if (hydrated) return;
  hydrated = true;

  if (Platform.OS === 'web') {
    try {
      const raw = globalThis.localStorage?.getItem(WEB_STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw) as {
          accessToken?: string;
          refreshToken?: string;
        };
        if (parsed.accessToken && parsed.refreshToken) {
          accessToken = parsed.accessToken;
          refreshToken = parsed.refreshToken;
        }
      }
    } catch {}
    return;
  }

  try {
    const db = getDb();
    if (db) {
      const row = db.getFirstSync<{
        access_token: string;
        refresh_token: string;
      }>('SELECT access_token, refresh_token FROM auth_session WHERE id = 1');
      if (row?.access_token && row?.refresh_token) {
        accessToken = row.access_token;
        refreshToken = row.refresh_token;
      }
    }
  } catch {}
}

export function subscribeAuthChange(listener: AuthListener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function getAccessToken(): string | null {
  hydrate();
  return accessToken;
}

export function getRefreshToken(): string | null {
  hydrate();
  return refreshToken;
}

export function setTokens(access: string, refresh: string): void {
  hydrated = true;
  accessToken = access;
  refreshToken = refresh;

  if (Platform.OS === 'web') {
    try {
      globalThis.localStorage?.setItem(
        WEB_STORAGE_KEY,
        JSON.stringify({ accessToken: access, refreshToken: refresh })
      );
    } catch {}
  } else {
    try {
      const db = getDb();
      if (db) {
        db.runSync(
          'INSERT OR REPLACE INTO auth_session (id, access_token, refresh_token) VALUES (1, ?, ?)',
          [access, refresh]
        );
      }
    } catch {}
  }

  notifyListeners();
}

export function clearTokens(): void {
  hydrated = true;
  accessToken = null;
  refreshToken = null;

  if (Platform.OS === 'web') {
    try {
      globalThis.localStorage?.removeItem(WEB_STORAGE_KEY);
    } catch {}
  } else {
    try {
      const db = getDb();
      if (db) {
        db.runSync('DELETE FROM auth_session WHERE id = 1');
      }
    } catch {}
  }

  notifyListeners();
}

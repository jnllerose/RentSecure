import * as SQLite from 'expo-sqlite';
import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import { Platform, useColorScheme } from 'react-native';

export type ThemePreference = 'light' | 'dark' | 'system';

export type AppColors = {
  bg: string;
  card: string;
  cardAlt: string;
  border: string;
  divider: string;
  text: string;
  textSecondary: string;
  muted: string;
  brand: string;
  primary: string;
  primaryDark: string;
  primarySoft: string;
  primarySoftText: string;
  awaySoft: string;
  awayBorder: string;
  awayText: string;
  danger: string;
  dangerSoft: string;
  dangerBorder: string;
  warning: string;
  warningSoft: string;
  warningText: string;
  warningSub: string;
  inputBg: string;
  inputBorder: string;
  placeholder: string;
  heroBg: string;
  heroBorder: string;
  heroText: string;
  heroSub: string;
  tabBg: string;
  tabBorder: string;
  tabInactive: string;
  switchTrackOff: string;
  switchTrackOn: string;
  overlay: string;
  pressed: string;
};

export const LIGHT_COLORS: AppColors = {
  bg: '#F3F6F4',
  card: '#FFFFFF',
  cardAlt: '#F7FAF8',
  border: '#E2E9E4',
  divider: '#EAEFEC',
  text: '#142921',
  textSecondary: '#43584F',
  muted: '#73857D',
  brand: '#153C32',
  primary: '#226E4E',
  primaryDark: '#173E31',
  primarySoft: '#DCEFE5',
  primarySoftText: '#14583D',
  awaySoft: '#FCEBD6',
  awayBorder: '#C77A22',
  awayText: '#8A4E0D',
  danger: '#C23535',
  dangerSoft: '#FDECEC',
  dangerBorder: '#E5B0B0',
  warning: '#D49A2A',
  warningSoft: '#FFF4DC',
  warningText: '#8A6016',
  warningSub: '#6E5221',
  inputBg: '#F6F9F7',
  inputBorder: '#D7E1DB',
  placeholder: '#8D9D95',
  heroBg: '#193C31',
  heroBorder: '#235143',
  heroText: '#FFFFFF',
  heroSub: '#C9DFD4',
  tabBg: '#FFFFFF',
  tabBorder: '#E2E9E4',
  tabInactive: '#829189',
  switchTrackOff: '#D3DDD7',
  switchTrackOn: '#88C5A6',
  overlay: 'rgba(8, 16, 13, 0.92)',
  pressed: '#E7EFEA',
};

export const DARK_COLORS: AppColors = {
  bg: '#0B1310',
  card: '#131E1A',
  cardAlt: '#192722',
  border: '#23342D',
  divider: '#1F2F28',
  text: '#ECF4F0',
  textSecondary: '#B8CBC2',
  muted: '#82978D',
  brand: '#7CE0B1',
  primary: '#32A875',
  primaryDark: '#1E6146',
  primarySoft: '#163529',
  primarySoftText: '#7CE0B1',
  awaySoft: '#2C1F11',
  awayBorder: '#E09538',
  awayText: '#F5BC70',
  danger: '#E35454',
  dangerSoft: '#331718',
  dangerBorder: '#692C2D',
  warning: '#E5B14B',
  warningSoft: '#2A2213',
  warningText: '#F2C672',
  warningSub: '#CBB17D',
  inputBg: '#0E1814',
  inputBorder: '#283B33',
  placeholder: '#677B72',
  heroBg: '#132B23',
  heroBorder: '#22473A',
  heroText: '#ECF4F0',
  heroSub: '#A7C6B8',
  tabBg: '#101A16',
  tabBorder: '#1E2D27',
  tabInactive: '#6D8177',
  switchTrackOff: '#2A3B34',
  switchTrackOn: '#256F50',
  overlay: 'rgba(4, 9, 7, 0.96)',
  pressed: '#1B2B25',
};

const WEB_THEME_KEY = 'rentsecure_theme_pref';
let dbInstance: SQLite.SQLiteDatabase | null = null;

function getPrefsDb(): SQLite.SQLiteDatabase | null {
  if (Platform.OS === 'web') return null;
  if (!dbInstance) {
    dbInstance = SQLite.openDatabaseSync('rentsecure_prefs.db');
    dbInstance.execSync(
      'CREATE TABLE IF NOT EXISTS app_prefs (key TEXT PRIMARY KEY, value TEXT NOT NULL)'
    );
  }
  return dbInstance;
}

function readStoredPreference(): ThemePreference {
  if (Platform.OS === 'web') {
    try {
      const val = globalThis.localStorage?.getItem(WEB_THEME_KEY);
      if (val === 'light' || val === 'dark' || val === 'system') return val;
    } catch {}
    return 'system';
  }
  try {
    const db = getPrefsDb();
    const row = db?.getFirstSync<{ value: string }>(
      "SELECT value FROM app_prefs WHERE key = 'theme_pref'"
    );
    if (
      row?.value === 'light' ||
      row?.value === 'dark' ||
      row?.value === 'system'
    ) {
      return row.value;
    }
  } catch {}
  return 'system';
}

function writeStoredPreference(pref: ThemePreference): void {
  if (Platform.OS === 'web') {
    try {
      globalThis.localStorage?.setItem(WEB_THEME_KEY, pref);
    } catch {}
    return;
  }
  try {
    const db = getPrefsDb();
    db?.runSync(
      "INSERT OR REPLACE INTO app_prefs (key, value) VALUES ('theme_pref', ?)",
      [pref]
    );
  } catch {}
}

type ThemeContextValue = {
  preference: ThemePreference;
  mode: 'light' | 'dark';
  isDark: boolean;
  colors: AppColors;
  setPreference: (pref: ThemePreference) => void;
  toggleTheme: () => void;
};

const ThemeContext = createContext<ThemeContextValue | null>(null);

export function AppThemeProvider({ children }: { children: ReactNode }) {
  const systemScheme = useColorScheme();
  const [preference, setPreferenceState] = useState<ThemePreference>(() =>
    readStoredPreference()
  );

  const mode: 'light' | 'dark' =
    preference === 'system'
      ? systemScheme === 'dark'
        ? 'dark'
        : 'light'
      : preference;

  const isDark = mode === 'dark';

  const setPreference = useCallback((next: ThemePreference) => {
    setPreferenceState(next);
    writeStoredPreference(next);
  }, []);

  const toggleTheme = useCallback(() => {
    const next: ThemePreference = isDark ? 'light' : 'dark';
    setPreferenceState(next);
    writeStoredPreference(next);
  }, [isDark]);

  const value = useMemo<ThemeContextValue>(
    () => ({
      preference,
      mode,
      isDark,
      colors: isDark ? DARK_COLORS : LIGHT_COLORS,
      setPreference,
      toggleTheme,
    }),
    [preference, mode, isDark, setPreference, toggleTheme]
  );

  return (
    <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
  );
}

export function useAppTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) {
    throw new Error('useAppTheme must be used inside AppThemeProvider');
  }
  return ctx;
}

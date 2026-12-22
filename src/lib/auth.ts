// In-memory JWT token store.
//
// Note: tokens live in memory only, so the user re-authenticates on app
// restart. For production, persist the refresh token with expo-secure-store
// (`npx expo install expo-secure-store`) and restore it on launch.

let accessToken: string | null = null;
let refreshToken: string | null = null;

export function getAccessToken(): string | null {
  return accessToken;
}

export function getRefreshToken(): string | null {
  return refreshToken;
}

export function setTokens(access: string, refresh: string): void {
  accessToken = access;
  refreshToken = refresh;
}

export function clearTokens(): void {
  accessToken = null;
  refreshToken = null;
}

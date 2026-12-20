// In-memory JWT token store.
//
// Note: tokens live in memory only, so the user re-authenticates on app
// restart. For production, persist the refresh token with expo-secure-store
// (`npx expo install expo-secure-store`) and restore it on launch.

let accessToken: string | null = null;

export function getAccessToken(): string | null {
  return accessToken;
}

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

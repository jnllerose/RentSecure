import { clearTokens, getAccessToken, getRefreshToken, setTokens } from './auth';

export type EventType = 'Intrusion' | 'Voice SOS' | 'Device Status';
export type SecurityMode = 'Home' | 'Away' | null;

export type SecurityEvent = {
  id: number;
  type: EventType;
  title: string;
  details: string;
  created_at: string;
  image_url: string | null;
  video_url: string | null;
  acknowledged_at: string | null;
};

export type Contact = {
  id: number;
  name: string;
  phone: string;
};

export type AppSettings = {
  intrusion_alerts: boolean;
  voice_sos_alerts: boolean;
  device_sounds: boolean;
  snapshot_alerts: boolean;
  acknowledgment_seconds: number;
};

export type DeviceStatus = {
  status: 'Online' | 'Offline' | 'Unknown';
  last_seen: string | null;
  firmware: string | null;
  mode: SecurityMode;
  door_open: boolean | null;
  door_updated_at: string | null;
  alarm_active?: boolean | null;
};

const API_BASE_URL = (
  process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8000'
).replace(/\/+$/, '');
const REQUEST_TIMEOUT_MS = 10_000;

export function facePreviewWsUrl(token: string): string {
  const wsBase = API_BASE_URL.replace(/^http:/i, 'ws:').replace(/^https:/i, 'wss:');
  return `${wsBase}/api/face-preview/ws?token=${encodeURIComponent(token)}`;
}

export function eventsWsUrl(token: string): string {
  const wsBase = API_BASE_URL.replace(/^http:/i, 'ws:').replace(/^https:/i, 'wss:');
  return `${wsBase}/api/events/ws?token=${encodeURIComponent(token)}`;
}

function connectionError(): Error {
  return new Error(
    `Could not connect to the RentSecure API at ${API_BASE_URL}. Make sure the backend is running and EXPO_PUBLIC_API_URL points to it. On a physical phone, use your computer's LAN IP instead of localhost.`
  );
}

async function fetchOnce(path: string, options: RequestInit): Promise<Response> {
  const token = getAccessToken();
  return fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
  });
}

function handleFetchError(error: unknown): never {
  if (error instanceof Error && error.name === 'AbortError') {
    throw new Error(
      `The RentSecure API at ${API_BASE_URL} did not respond within ${REQUEST_TIMEOUT_MS / 1000} seconds. Check that the backend is running and the API URL is correct.`
    );
  }
  if (error instanceof TypeError) throw connectionError();
  throw error;
}

export async function refreshSession(): Promise<'ok' | 'invalid' | 'offline'> {
  const refresh = getRefreshToken();
  if (!refresh) return 'invalid';
  try {
    const res = await fetch(`${API_BASE_URL}/api/auth/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refresh }),
    });
    if (res.status === 401 || res.status === 403) {
      return 'invalid';
    }
    if (!res.ok) return 'offline';
    const data = (await res.json()) as TokenPair;
    setTokens(data.access_token, data.refresh_token);
    return 'ok';
  } catch {
    return 'offline';
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  timeoutMs: number = REQUEST_TIMEOUT_MS
): Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs);

  try {
    let response: Response;
    try {
      response = await fetchOnce(path, { ...options, signal: controller.signal });
    } catch (error) {
      handleFetchError(error);
    }

    // If the access token expired, refresh it once and retry.
    if (response.status === 401 && getRefreshToken()) {
      const status = await refreshSession();
      if (status === 'ok') {
        try {
          response = await fetchOnce(path, { ...options, signal: controller.signal });
        } catch (error) {
          handleFetchError(error);
        }
      } else if (status === 'invalid') {
        clearTokens();
      }
    }

    if (!response.ok) {
      const detail = await response.text();
      throw new Error(
        `API request failed (${response.status}): ${detail || response.statusText}`
      );
    }

    if (response.status === 204) {
      return undefined as T;
    }

    return (await response.json()) as T;
  } finally {
    clearTimeout(timeout);
  }
}

export type TokenPair = {
  access_token: string;
  refresh_token: string;
  token_type: string;
};

export type FaceProfile = {
  name: string;
  image_count: number;
};

export type Device = {
  device_id: string;
  name: string;
  owner_user_id: number | null;
  created_at: string | null;
  face_status: string | null;
  face_image_count: number | null;
  face_label: string | null;
  face_updated_at: string | null;
  registered_faces: FaceProfile[];
};

export const api = {
  login: (phone: string, password: string) =>
    request<TokenPair>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ phone, password }),
    }),
  register: (fullName: string, phone: string, password: string) =>
    request<TokenPair>('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify({ full_name: fullName, phone, password }),
    }),
  logout: (refreshToken: string) =>
    request<void>('/api/auth/logout', {
      method: 'POST',
      body: JSON.stringify({ refresh_token: refreshToken }),
    }),
  getDevices: () => request<Device[]>('/api/devices'),
  registerDevice: (deviceId: string, secret: string, name: string) =>
    request<Device>('/api/devices', {
      method: 'POST',
      body: JSON.stringify({ device_id: deviceId, secret, name }),
    }),
  deleteDevice: (id: string) =>
    request<void>(`/api/devices/${id}`, { method: 'DELETE' }),
  transferDevice: (id: string) =>
    request<{ transferred: boolean; device_id: string }>(`/api/devices/${id}/transfer`, {
      method: 'POST',
    }),
  startFaceEnrollment: () =>
    request<{ status: string; device_id: string }>('/api/face-enrollment', {
      method: 'POST',
    }),
  startFaceCollection: () =>
    request<{ status: string; device_id: string }>('/api/face-enrollment/start', {
      method: 'POST',
    }),
  confirmFaceEnrollment: (name: string) =>
    request<{ status: string; device_id: string; label: string }>(
      '/api/face-enrollment/confirm',
      {
        method: 'POST',
        body: JSON.stringify({ name }),
      }
    ),
  cancelFaceEnrollment: () =>
    request<{ status: string; device_id: string }>('/api/face-enrollment/cancel', {
      method: 'POST',
    }),
  deleteRegisteredFace: (name: string) =>
    request<{ registered_faces: FaceProfile[] }>(
      `/api/face-enrollment/faces/${encodeURIComponent(name)}`,
      { method: 'DELETE' }
    ),
  getFacePreview: (since?: string | null) =>
    request<{ frame: string | null; updated_at: string | null; unchanged?: boolean }>(
      since ? `/api/face-preview?since=${encodeURIComponent(since)}` : '/api/face-preview',
      {},
      4_000
    ),
  getEvents: () => request<SecurityEvent[]>('/api/events'),
  acknowledgeEvent: (id: number) =>
    request<SecurityEvent>(`/api/events/${id}/ack`, { method: 'POST' }),
  registerPushToken: (token: string, platform: string) =>
    request<{ registered: boolean }>('/api/push-tokens', {
      method: 'POST',
      body: JSON.stringify({ token, platform }),
    }),
  unregisterPushToken: (token: string, platform: string) =>
    request<void>('/api/push-tokens', {
      method: 'DELETE',
      body: JSON.stringify({ token, platform }),
    }),
  createEvent: (event: Omit<SecurityEvent, 'id' | 'created_at'>) =>
    request<SecurityEvent>('/api/events', {
      method: 'POST',
      body: JSON.stringify(event),
    }),
  clearEvents: () =>
    request<void>('/api/events', { method: 'DELETE' }),
  getContacts: () => request<Contact[]>('/api/contacts'),
  createContact: (contact: Omit<Contact, 'id'>) =>
    request<Contact>('/api/contacts', {
      method: 'POST',
      body: JSON.stringify(contact),
    }),
  updateContact: (id: number, contact: Omit<Contact, 'id'>) =>
    request<Contact>(`/api/contacts/${id}`, {
      method: 'PUT',
      body: JSON.stringify(contact),
    }),
  deleteContact: (id: number) =>
    request<void>(`/api/contacts/${id}`, { method: 'DELETE' }),
  getSettings: () => request<AppSettings>('/api/settings'),
  updateSettings: (settings: Partial<AppSettings>) =>
    request<AppSettings>('/api/settings', {
      method: 'PUT',
      body: JSON.stringify(settings),
    }),
  getMode: () => request<{ mode: SecurityMode }>('/api/mode'),
  updateMode: (mode: SecurityMode) =>
    request<{ mode: SecurityMode }>('/api/mode', {
      method: 'PUT',
      body: JSON.stringify({ mode }),
    }),
  getDeviceStatus: () => request<DeviceStatus>('/api/device/status'),
  silenceAlarm: () =>
    request<DeviceStatus>('/api/device/silence', { method: 'POST' }),
  getMediaUrl: (key: string) =>
    request<{ url: string; object_key: string }>(
      `/api/uploads/presign?key=${encodeURIComponent(key)}`
    ),
};

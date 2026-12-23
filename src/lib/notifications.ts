import Constants from 'expo-constants';
import * as Device from 'expo-device';
import {
  AndroidImportance,
  addNotificationResponseReceivedListener,
  getExpoPushTokenAsync,
  getPermissionsAsync,
  requestPermissionsAsync,
  scheduleNotificationAsync,
  setNotificationChannelAsync,
  setNotificationHandler,
} from 'expo-notifications';
import { router } from 'expo-router';
import { useEffect, useRef } from 'react';
import { Platform } from 'react-native';

import { api, eventsWsUrl, type SecurityEvent } from './api';

let handlerConfigured = false;
let activePushToken: string | null = null;

function ensureHandlerConfigured() {
  if (handlerConfigured || Platform.OS === 'web') return;
  handlerConfigured = true;
  setNotificationHandler({
    handleNotification: async () => ({
      shouldShowBanner: true,
      shouldShowList: true,
      shouldPlaySound: true,
      shouldSetBadge: false,
    }),
  });
}

async function ensureChannel() {
  if (Platform.OS !== 'android') return;
  await setNotificationChannelAsync('security-alerts', {
    name: 'Security Alerts',
    importance: AndroidImportance.MAX,
    vibrationPattern: [0, 300, 200, 300],
    sound: 'default',
  });
}

export async function registerPushTokenWithBackend(): Promise<void> {
  if (Platform.OS === 'web') return;
  ensureHandlerConfigured();

  try {
    await ensureChannel();
    const { status: existing } = await getPermissionsAsync();
    let finalStatus = existing;
    if (existing !== 'granted') {
      const { status } = await requestPermissionsAsync();
      finalStatus = status;
    }
    if (finalStatus !== 'granted' || !Device.isDevice) {
      return;
    }

    const projectId =
      Constants?.expoConfig?.extra?.eas?.projectId ??
      Constants?.easConfig?.projectId;

    // Note: on Android Expo Go (SDK 53+), getExpoPushTokenAsync is unsupported;
    // catch cleanly so local live-alert notifications via WebSocket still work.
    const tokenRes = await getExpoPushTokenAsync(
      projectId ? { projectId } : undefined
    );
    const pushToken = tokenRes.data;
    if (pushToken) {
      activePushToken = pushToken;
      await api.registerPushToken(pushToken, Platform.OS);
    }
  } catch {
    // Ignore in Expo Go / simulator; live WebSocket local notifications stay active.
  }
}

export async function clearPushTokenWithBackend(): Promise<void> {
  const token = activePushToken;
  activePushToken = null;
  if (!token) return;
  try {
    await api.unregisterPushToken(token, Platform.OS);
  } catch {}
}

export function useSecurityAlertNotifications(token: string | null) {
  const seenIdsRef = useRef<Set<number>>(new Set());

  useEffect(() => {
    if (!token || Platform.OS === 'web') return;
    ensureHandlerConfigured();
    void registerPushTokenWithBackend();

    const sub = addNotificationResponseReceivedListener(() => {
      router.push('/(tabs)/events');
    });

    let active = true;
    let ws: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;

    function connect() {
      if (!active || !token) return;
      try {
        ws = new WebSocket(eventsWsUrl(token));
        ws.onmessage = (event) => {
          if (!active) return;
          try {
            const ev = JSON.parse(String(event.data)) as SecurityEvent;
            if (!ev?.id || seenIdsRef.current.has(ev.id)) return;
            seenIdsRef.current.add(ev.id);
            void scheduleNotificationAsync({
              content: {
                title: `RentSecure Alert: ${ev.type}`,
                body: ev.details ? `${ev.title} — ${ev.details}` : ev.title,
                sound: 'default',
                data: { event_id: ev.id, type: ev.type },
              },
              trigger: null,
            });
          } catch {}
        };
        ws.onclose = () => {
          if (!active) return;
          reconnectTimer = setTimeout(connect, 4000);
        };
        ws.onerror = () => {
          try {
            ws?.close();
          } catch {}
        };
      } catch {
        reconnectTimer = setTimeout(connect, 5000);
      }
    }

    connect();

    return () => {
      active = false;
      sub.remove();
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (ws) {
        try {
          ws.close();
        } catch {}
      }
    };
  }, [token]);
}

import * as SQLite from 'expo-sqlite';
import { Platform } from 'react-native';

const memoryStore = new Map<string, string>();
let dbInstance: SQLite.SQLiteDatabase | null = null;

function getDb(): SQLite.SQLiteDatabase | null {
  if (Platform.OS === 'web') return null;
  if (!dbInstance) {
    dbInstance = SQLite.openDatabaseSync('rentsecure_ble.db');
    dbInstance.execSync(
      'CREATE TABLE IF NOT EXISTS device_secrets (device_id TEXT PRIMARY KEY, secret TEXT NOT NULL)'
    );
  }
  return dbInstance;
}

export function saveDeviceSecret(deviceId: string, secret: string): void {
  if (!deviceId || !secret) return;
  memoryStore.set(deviceId, secret);
  try {
    const db = getDb();
    if (db) {
      db.runSync(
        'INSERT OR REPLACE INTO device_secrets (device_id, secret) VALUES (?, ?)',
        [deviceId, secret]
      );
    }
  } catch {}
}

export function getDeviceSecret(deviceId: string): string | null {
  const mem = memoryStore.get(deviceId);
  if (mem) return mem;
  try {
    const db = getDb();
    if (db) {
      const row = db.getFirstSync<{ secret: string }>(
        'SELECT secret FROM device_secrets WHERE device_id = ?',
        [deviceId]
      );
      if (row?.secret) {
        memoryStore.set(deviceId, row.secret);
        return row.secret;
      }
    }
  } catch {}
  return null;
}

export function removeDeviceSecret(deviceId: string): void {
  memoryStore.delete(deviceId);
  try {
    const db = getDb();
    if (db) {
      db.runSync('DELETE FROM device_secrets WHERE device_id = ?', [deviceId]);
    }
  } catch {}
}

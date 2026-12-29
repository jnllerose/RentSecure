import { PermissionsAndroid, Platform } from 'react-native';
import type { BleManager, Device as BleDevice, Subscription } from 'react-native-ble-plx';

import { getDeviceSecret } from './device-secrets';
import {
  base64ToBytes,
  bytesToBase64,
  bytesToUtf8,
  hmacSha256Hex,
  utf8ToBytes,
} from './hmac';

export const RENTSECURE_SERVICE_UUID = '7a6c0001-4b8e-4c9a-9f12-72656e747365';
export const CHAR_STATUS_UUID = '7a6c0002-4b8e-4c9a-9f12-72656e747365';
export const CHAR_PAIR_UUID = '7a6c0003-4b8e-4c9a-9f12-72656e747365';
export const CHAR_CONTROL_UUID = '7a6c0004-4b8e-4c9a-9f12-72656e747365';
export const CHAR_RESPONSE_UUID = '7a6c0005-4b8e-4c9a-9f12-72656e747365';

export type BleLiveStatus = {
  paired: boolean;
  device_id: string;
  mode: 'Home' | 'Away' | null;
  door_open: boolean | null;
  alarm_active?: boolean;
  wifi_connected: boolean;
  ssid: string | null;
  lan_ip: string | null;
  local_port: number;
  firmware: string;
  thermal_ok: boolean;
  face_count: number;
};

export type ScannedBleDevice = {
  id: string;
  name: string;
  rssi: number | null;
};

let manager: BleManager | null = null;

function getBleManager(): BleManager {
  if (Platform.OS === 'web') {
    throw new Error('Bluetooth is not supported on web.');
  }
  if (!manager) {
    // Lazy require so Expo Go shows a clear message instead of crashing at import time.
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const { BleManager: PlxBleManager } = require('react-native-ble-plx') as typeof import('react-native-ble-plx');
    manager = new PlxBleManager();
  }
  return manager;
}

export async function requestBlePermissions(): Promise<boolean> {
  if (Platform.OS === 'ios') return true;
  if (Platform.OS !== 'android') return false;

  const apiLevel = Number(Platform.Version);
  if (apiLevel >= 31) {
    const res = await PermissionsAndroid.requestMultiple([
      PermissionsAndroid.PERMISSIONS.BLUETOOTH_SCAN,
      PermissionsAndroid.PERMISSIONS.BLUETOOTH_CONNECT,
    ]);
    return (
      res[PermissionsAndroid.PERMISSIONS.BLUETOOTH_SCAN] === PermissionsAndroid.RESULTS.GRANTED &&
      res[PermissionsAndroid.PERMISSIONS.BLUETOOTH_CONNECT] === PermissionsAndroid.RESULTS.GRANTED
    );
  }
  const loc = await PermissionsAndroid.request(
    PermissionsAndroid.PERMISSIONS.ACCESS_FINE_LOCATION
  );
  return loc === PermissionsAndroid.RESULTS.GRANTED;
}

export function scanRentSecureDevices(
  onDevice: (device: ScannedBleDevice) => void,
  onError: (err: Error) => void,
  durationMs = 8000
): () => void {
  let mgr: BleManager;
  try {
    mgr = getBleManager();
  } catch (e) {
    onError(e instanceof Error ? e : new Error('Bluetooth unavailable (requires Development Build).'));
    return () => {};
  }

  const seen = new Set<string>();
  let stopped = false;

  const stop = () => {
    if (stopped) return;
    stopped = true;
    try {
      mgr.stopDeviceScan();
    } catch {}
  };

  try {
    mgr.startDeviceScan(null, null, (err, dev) => {
      if (stopped) return;
      if (err) {
        stop();
        onError(new Error(err.message || 'Bluetooth scan failed.'));
        return;
      }
      if (!dev) return;
      const name = dev.name || dev.localName || '';
      const hasUuid = dev.serviceUUIDs?.some(
        (u) => u.toLowerCase() === RENTSECURE_SERVICE_UUID
      );
      if (!hasUuid && !name.startsWith('RentSecure')) return;
      if (seen.has(dev.id)) return;
      seen.add(dev.id);
      onDevice({ id: dev.id, name: name || dev.id, rssi: dev.rssi });
    });
  } catch (e) {
    onError(
      new Error(
        e instanceof Error
          ? e.message
          : 'Bluetooth requires a Development Build (not supported in Expo Go).'
      )
    );
    return () => {};
  }

  const timer = setTimeout(stop, durationMs);
  return () => {
    clearTimeout(timer);
    stop();
  };
}

function encodeBleChunks(jsonStr: string, maxPayload = 120): string[] {
  const bytes = utf8ToBytes(jsonStr);
  const total = Math.max(1, Math.ceil(bytes.length / maxPayload));
  const out: string[] = [];
  for (let seq = 0; seq < total; seq++) {
    const slice = bytes.slice(seq * maxPayload, (seq + 1) * maxPayload);
    const frame = new Uint8Array(2 + slice.length);
    frame[0] = seq;
    frame[1] = total;
    frame.set(slice, 2);
    out.push(bytesToBase64(frame));
  }
  return out;
}

class BleChunkAssembler {
  private buf = new Map<number, Uint8Array>();
  private total: number | null = null;

  feedBase64(b64: string): string | null {
    const bytes = base64ToBytes(b64);
    if (bytes.length === 0) return null;
    if (bytes[0] === 0x7b) {
      this.reset();
      return bytesToUtf8(bytes);
    }
    if (bytes.length < 2) return null;
    const seq = bytes[0];
    const total = bytes[1];
    if (total === 0 || seq >= total) {
      this.reset();
      return null;
    }
    if (this.total !== total) {
      this.buf.clear();
      this.total = total;
    }
    this.buf.set(seq, bytes.slice(2));
    if (this.buf.size === total) {
      const len = Array.from(this.buf.values()).reduce((a, b) => a + b.length, 0);
      const joined = new Uint8Array(len);
      let off = 0;
      for (let i = 0; i < total; i++) {
        const part = this.buf.get(i)!;
        joined.set(part, off);
        off += part.length;
      }
      this.reset();
      return bytesToUtf8(joined);
    }
    return null;
  }

  reset() {
    this.buf.clear();
    this.total = null;
  }
}

export class RentSecureBleSession {
  private device: BleDevice;
  private statusSub: Subscription | null = null;
  private respSub: Subscription | null = null;
  private assembler = new BleChunkAssembler();
  private pending = new Map<
    string,
    { resolve: (v: Record<string, unknown>) => void; reject: (e: Error) => void }
  >();
  private cmdQueue: Promise<unknown> = Promise.resolve();

  private constructor(device: BleDevice) {
    this.device = device;
  }

  static async connect(
    peripheralId: string,
    onStatus?: (status: BleLiveStatus) => void
  ): Promise<RentSecureBleSession> {
    const mgr = getBleManager();
    const dev = await mgr.connectToDevice(peripheralId, { timeout: 10_000 });
    await dev.discoverAllServicesAndCharacteristics();
    if (Platform.OS === 'android') {
      try {
        await dev.requestMTU(247);
      } catch {}
    }

    const session = new RentSecureBleSession(dev);
    session.respSub = dev.monitorCharacteristicForService(
      RENTSECURE_SERVICE_UUID,
      CHAR_RESPONSE_UUID,
      (err, ch) => {
        if (err || !ch?.value) return;
        const text = session.assembler.feedBase64(ch.value);
        if (!text) return;
        try {
          const parsed = JSON.parse(text) as Record<string, unknown>;
          const id = String(parsed.id ?? '');
          const waiter = session.pending.get(id);
          if (waiter) {
            session.pending.delete(id);
            waiter.resolve(parsed);
          }
        } catch {}
      }
    );

    if (onStatus) {
      session.statusSub = dev.monitorCharacteristicForService(
        RENTSECURE_SERVICE_UUID,
        CHAR_STATUS_UUID,
        (err, ch) => {
          if (err || !ch?.value) return;
          try {
            const parsed = JSON.parse(bytesToUtf8(base64ToBytes(ch.value))) as BleLiveStatus;
            onStatus(parsed);
          } catch {}
        }
      );
    }

    // Allow Android BLE stack time to complete CCCD notification subscription
    await new Promise((r) => setTimeout(r, 250));

    return session;
  }

  async readStatus(): Promise<BleLiveStatus> {
    const ch = await this.device.readCharacteristicForService(
      RENTSECURE_SERVICE_UUID,
      CHAR_STATUS_UUID
    );
    if (!ch.value) throw new Error('Empty BLE status');
    return JSON.parse(bytesToUtf8(base64ToBytes(ch.value))) as BleLiveStatus;
  }

  async readPairInfo(): Promise<{ device_id: string; secret?: string; error?: string }> {
    const ch = await this.device.readCharacteristicForService(
      RENTSECURE_SERVICE_UUID,
      CHAR_PAIR_UUID
    );
    if (!ch.value) throw new Error('Empty BLE pairing info');
    return JSON.parse(bytesToUtf8(base64ToBytes(ch.value)));
  }

  private sendRawCommand(payload: Record<string, unknown>): Promise<Record<string, unknown>> {
    const run = async (): Promise<Record<string, unknown>> => {
      const id = `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
      const body = JSON.stringify({ ...payload, id });
      const frames = encodeBleChunks(body);

      const waiter = new Promise<Record<string, unknown>>((resolve, reject) => {
        const timer = setTimeout(() => {
          this.pending.delete(id);
          reject(new Error(`BLE command timed out (${String(payload.cmd)})`));
        }, 15_000);
        this.pending.set(id, {
          resolve: (val) => {
            clearTimeout(timer);
            resolve(val);
          },
          reject: (err) => {
            clearTimeout(timer);
            reject(err);
          },
        });
      });

      for (const frame of frames) {
        await this.device.writeCharacteristicWithResponseForService(
          RENTSECURE_SERVICE_UUID,
          CHAR_CONTROL_UUID,
          frame
        );
      }
      const res = await waiter;
      if (res.ok === false) {
        throw new Error(String(res.error || 'BLE command failed'));
      }
      return res;
    };

    const next = this.cmdQueue.then(run, run);
    this.cmdQueue = next.catch(() => {});
    return next;
  }

  async sendCommand(
    cmd: string,
    params: Record<string, unknown> = {},
    deviceId?: string,
    explicitSecret?: string
  ): Promise<Record<string, unknown>> {
    const chRes = await this.sendRawCommand({ cmd: 'get_challenge' });
    const data = (chRes.data ?? {}) as { nonce?: string; paired?: boolean };
    const payload: Record<string, unknown> = { cmd, ...params };

    if (data.paired && data.nonce) {
      const secret = explicitSecret ?? (deviceId ? getDeviceSecret(deviceId) : null);
      if (!secret) {
        throw new Error(
          'Missing device secret on this phone. Re-pair or enter the device secret first.'
        );
      }
      payload.auth = hmacSha256Hex(secret, `${data.nonce}:${cmd}`);
    }

    return this.sendRawCommand(payload);
  }

  async disconnect(): Promise<void> {
    try {
      this.statusSub?.remove();
      this.respSub?.remove();
    } catch {}
    try {
      await this.device.cancelConnection();
    } catch {}
  }
}

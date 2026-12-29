import { router } from 'expo-router';
import { memo, useCallback, useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  Image,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';

import { api, type FaceProfile } from '@/lib/api';
import {
  RentSecureBleSession,
  requestBlePermissions,
  scanRentSecureDevices,
  type BleLiveStatus,
  type ScannedBleDevice,
} from '@/lib/ble';
import {
  getDeviceSecret,
  removeDeviceSecret,
  saveDeviceSecret,
} from '@/lib/device-secrets';

const TARGET_FACE_COUNT = 50;
const GUIDANCE = ['Look straight', 'Turn left', 'Turn right', 'Look up', 'Look down'];

const LanPreviewImage = memo(function LanPreviewImage({ frame }: { frame: string }) {
  return (
    <Image
      source={{ uri: `data:image/jpeg;base64,${frame}` }}
      style={styles.preview}
      fadeDuration={0}
    />
  );
});

export default function DeviceBleScreen() {
  const [scanning, setScanning] = useState(false);
  const [found, setFound] = useState<ScannedBleDevice[]>([]);
  const [connecting, setConnecting] = useState(false);
  const [connectedName, setConnectedName] = useState<string | null>(null);
  const [status, setStatus] = useState<BleLiveStatus | null>(null);
  const [secretInput, setSecretInput] = useState('');
  const [secretTick, setSecretTick] = useState(0);
  const hasLocalSecret = Boolean(
    secretTick >= 0 && status?.device_id && getDeviceSecret(status.device_id)
  );

  const [ssids, setSsids] = useState<string[]>([]);
  const [wifiSsid, setWifiSsid] = useState('');
  const [wifiPass, setWifiPass] = useState('');
  const [busyAction, setBusyAction] = useState<string | null>(null);

  // LAN offline face enrollment state
  const [lanUrl, setLanUrl] = useState<string | null>(null);
  const [lanToken, setLanToken] = useState<string | null>(null);
  const [lanPhase, setLanPhase] = useState<
    'idle' | 'preview' | 'collecting' | 'naming' | 'training'
  >('idle');
  const [lanPreview, setLanPreview] = useState<string | null>(null);
  const [lanCount, setLanCount] = useState(0);
  const [lanGuidance, setLanGuidance] = useState('');
  const [lanFaceName, setLanFaceName] = useState('');
  const [lanFaces, setLanFaces] = useState<FaceProfile[]>([]);

  const sessionRef = useRef<RentSecureBleSession | null>(null);
  const stopScanRef = useRef<(() => void) | null>(null);

  useEffect(() => {
    return () => {
      stopScanRef.current?.();
      void sessionRef.current?.disconnect();
    };
  }, []);

  async function startScan() {
    const granted = await requestBlePermissions();
    if (!granted) {
      Alert.alert(
        'Bluetooth Permission Needed',
        'Allow Bluetooth permissions to find nearby RentSecure devices.'
      );
      return;
    }
    stopScanRef.current?.();
    setFound([]);
    setScanning(true);
    stopScanRef.current = scanRentSecureDevices(
      (dev) => setFound((prev) => (prev.some((d) => d.id === dev.id) ? prev : [...prev, dev])),
      (err) => {
        setScanning(false);
        Alert.alert('Bluetooth Unavailable', err.message);
      },
      8000
    );
    setTimeout(() => setScanning(false), 8100);
  }

  async function connectTo(dev: ScannedBleDevice) {
    stopScanRef.current?.();
    setScanning(false);
    setConnecting(true);
    try {
      await sessionRef.current?.disconnect();
      const session = await RentSecureBleSession.connect(dev.id, (next) => {
        setStatus(next);
      });
      sessionRef.current = session;
      const initial = await session.readStatus();
      setStatus(initial);
      setConnectedName(dev.name);
      setSecretTick((t) => t + 1);
    } catch (e) {
      Alert.alert(
        'Connection Failed',
        e instanceof Error ? e.message : 'Could not connect via Bluetooth.'
      );
    } finally {
      setConnecting(false);
    }
  }

  async function disconnect() {
    setLanPhase('idle');
    setLanPreview(null);
    setLanToken(null);
    if (sessionRef.current && status) {
      try {
        await sessionRef.current.sendCommand('stop_lan_preview', {}, status.device_id);
      } catch {}
    }
    await sessionRef.current?.disconnect();
    sessionRef.current = null;
    setConnectedName(null);
    setStatus(null);
  }

  async function runBleAction(
    label: string,
    fn: (session: RentSecureBleSession, cur: BleLiveStatus) => Promise<void>
  ) {
    const session = sessionRef.current;
    if (!session || !status) return;
    setBusyAction(label);
    try {
      await fn(session, status);
    } catch (e) {
      Alert.alert(
        'Device Action Failed',
        e instanceof Error ? e.message : 'Please check Bluetooth connection.'
      );
    } finally {
      setBusyAction(null);
    }
  }

  async function pairOverBle() {
    await runBleAction('pairing', async (session) => {
      const info = await session.readPairInfo();
      if (info.error || !info.secret) {
        throw new Error(info.error || 'Device is already paired.');
      }
      saveDeviceSecret(info.device_id, info.secret);
      setSecretTick((t) => t + 1);
      await session.sendCommand('claim', { secret: info.secret }, info.device_id, info.secret);
      let cloudLinked = false;
      try {
        await api.registerDevice(info.device_id, info.secret, 'RentSecure Pi');
        cloudLinked = true;
      } catch {
        // Offline claim succeeded on Pi; backend registration can run once online.
      }
      const next = await session.readStatus();
      setStatus(next);
      Alert.alert(
        'Paired',
        cloudLinked
          ? 'Device paired via Bluetooth and linked to your cloud account.'
          : 'Device paired via Bluetooth (offline). Cloud link will complete once online.'
      );
    });
  }

  async function setOfflineMode(mode: 'Home' | 'Away') {
    await runBleAction(`mode_${mode}`, async (session, cur) => {
      const res = await session.sendCommand('set_mode', { mode }, cur.device_id);
      if (res.data) setStatus(res.data as BleLiveStatus);
    });
  }

  async function scanWifi() {
    await runBleAction('wifi_scan', async (session, cur) => {
      const res = await session.sendCommand('wifi_scan', {}, cur.device_id);
      const data = (res.data ?? {}) as { ssids?: string[] };
      const list = data.ssids ?? [];
      setSsids(list);
      if (list.length > 0 && !wifiSsid) setWifiSsid(list[0]);
    });
  }

  async function connectWifi() {
    if (!wifiSsid.trim()) {
      Alert.alert('Wi-Fi Required', 'Select or enter a Wi-Fi network name.');
      return;
    }
    await runBleAction('wifi_connect', async (session, cur) => {
      const res = await session.sendCommand(
        'wifi_connect',
        { ssid: wifiSsid.trim(), password: wifiPass },
        cur.device_id
      );
      const data = (res.data ?? {}) as { ssid?: string; lan_ip?: string };
      const next = await session.readStatus();
      setStatus(next);
      Alert.alert(
        'Wi-Fi Connected',
        `Connected to ${data.ssid || wifiSsid}${data.lan_ip ? ` (${data.lan_ip})` : ''}.`
      );
    });
  }

  async function silenceAlarmBle() {
    await runBleAction('silence', async (session, cur) => {
      const res = await session.sendCommand('silence_alarm', {}, cur.device_id);
      if (res.data) setStatus(res.data as BleLiveStatus);
      Alert.alert('Silenced', 'Buzzer silenced over Bluetooth.');
    });
  }

  async function testBuzzer() {
    await runBleAction('buzzer', async (session, cur) => {
      await session.sendCommand('test_buzzer', {}, cur.device_id);
    });
  }

  function confirmFactoryReset() {
    Alert.alert(
      'Transfer Ownership / Factory Reset',
      'This wipes local owner data, enrolled faces, and Wi-Fi pairing on the Pi so a new buyer can pair it.\n\nYour previous event history stays safely in your account.',
      [
        { text: 'Cancel', style: 'cancel' },
        {
          text: 'Reset Pi',
          style: 'destructive',
          onPress: () =>
            void runBleAction('reset', async (session, cur) => {
              await session.sendCommand('factory_reset', {}, cur.device_id);
              try {
                await api.transferDevice(cur.device_id);
              } catch {}
              removeDeviceSecret(cur.device_id);
              setSecretTick((t) => t + 1);
              setLanPhase('idle');
              setLanPreview(null);
              const next = await session.readStatus();
              setStatus(next);
              Alert.alert(
                'Factory Reset Complete',
                'Pi is ready for a new owner. Your past event history was preserved.'
              );
            }),
        },
      ]
    );
  }

  const refreshLanFaces = useCallback(async (httpBase: string, token: string | null) => {
    try {
      const res = await fetch(`${httpBase}/api/status`, {
        headers: token ? { 'X-Lan-Token': token } : undefined,
      });
      if (!res.ok) return null;
      const body = (await res.json()) as {
        face_status: string;
        face_image_count: number;
        registered_faces: FaceProfile[];
      };
      setLanFaces(body.registered_faces ?? []);
      return body;
    } catch {
      return null;
    }
  }, []);

  async function openLanFacePreview() {
    await runBleAction('lan_preview', async (session, cur) => {
      const res = await session.sendCommand('start_lan_preview', {}, cur.device_id);
      const data = (res.data ?? {}) as { http_url?: string; lan_token?: string };
      if (!data.http_url) throw new Error('Pi is not connected to a Wi-Fi LAN yet.');
      const tok = data.lan_token ?? null;
      setLanUrl(data.http_url);
      setLanToken(tok);
      setLanPhase('preview');
      setLanPreview(null);
      setLanCount(0);
      await refreshLanFaces(data.http_url, tok);
    });
  }

  useEffect(() => {
    if (!lanUrl || (lanPhase !== 'preview' && lanPhase !== 'collecting')) return;
    let active = true;
    const qs = lanToken ? `?token=${encodeURIComponent(lanToken)}` : '';
    const wsUrl = lanUrl.replace(/^http:/i, 'ws:') + `/ws/face-preview${qs}`;
    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(wsUrl);
      ws.onmessage = (ev) => {
        if (!active) return;
        try {
          const msg = JSON.parse(String(ev.data)) as { frame?: string };
          if (msg.frame) setLanPreview(msg.frame);
        } catch {}
      };
    } catch {}
    return () => {
      active = false;
      try {
        ws?.close();
      } catch {}
    };
  }, [lanUrl, lanToken, lanPhase]);

  useEffect(() => {
    if (!lanUrl || lanPhase !== 'collecting') return;
    let i = 0;
    let active = true;
    const timer = setInterval(async () => {
      setLanGuidance(GUIDANCE[Math.floor(i / 2) % GUIDANCE.length]);
      i++;
      const st = await refreshLanFaces(lanUrl, lanToken);
      if (!active || !st) return;
      setLanCount(st.face_image_count ?? 0);
      if (st.face_status === 'collected') {
        setLanPhase('naming');
        setLanPreview(null);
      } else if (st.face_status === 'failed') {
        setLanPhase('idle');
        setLanPreview(null);
        Alert.alert('Capture Failed', 'Try again in better light.');
      }
    }, 600);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [lanUrl, lanToken, lanPhase, refreshLanFaces]);

  async function startLanCapture() {
    if (!lanUrl) return;
    try {
      await fetch(`${lanUrl}/api/face/start`, {
        method: 'POST',
        headers: lanToken ? { 'X-Lan-Token': lanToken } : undefined,
      });
      setLanCount(0);
      setLanPhase('collecting');
      setLanGuidance(GUIDANCE[0]);
    } catch {
      Alert.alert('LAN Unreachable', 'Make sure your phone is on the same Wi-Fi network as the Pi.');
    }
  }

  async function confirmLanFaceName() {
    if (!lanUrl || !lanFaceName.trim()) {
      Alert.alert('Name required', 'Enter a name for this face.');
      return;
    }
    setLanPhase('training');
    try {
      const res = await fetch(`${lanUrl}/api/face/confirm`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(lanToken ? { 'X-Lan-Token': lanToken } : {}),
        },
        body: JSON.stringify({ name: lanFaceName.trim() }),
      });
      const data = (await res.json()) as {
        ok: boolean;
        image_count: number;
        registered_faces: FaceProfile[];
      };
      setLanFaces(data.registered_faces ?? []);
      setLanPhase('idle');
      setLanFaceName('');
      Alert.alert(
        data.ok ? 'Face Trained' : 'Training Failed',
        data.ok
          ? `Trained ${data.image_count} face images locally over LAN.`
          : 'Could not train face model.'
      );
    } catch {
      setLanPhase('naming');
      Alert.alert('Error', 'Could not reach Pi over LAN.');
    }
  }

  async function cancelLanEnrollment() {
    if (lanUrl) {
      try {
        await fetch(`${lanUrl}/api/face/cancel`, {
          method: 'POST',
          headers: lanToken ? { 'X-Lan-Token': lanToken } : undefined,
        });
      } catch {}
    }
    if (sessionRef.current && status) {
      try {
        await sessionRef.current.sendCommand('stop_lan_preview', {}, status.device_id);
      } catch {}
    }
    setLanToken(null);
    setLanPhase('idle');
    setLanPreview(null);
  }

  async function deleteLanFace(name: string) {
    if (!lanUrl) return;
    try {
      const res = await fetch(`${lanUrl}/api/face/${encodeURIComponent(name)}`, {
        method: 'DELETE',
        headers: lanToken ? { 'X-Lan-Token': lanToken } : undefined,
      });
      const data = (await res.json()) as { registered_faces?: FaceProfile[] };
      setLanFaces(data.registered_faces ?? []);
    } catch {
      Alert.alert('Error', 'Could not remove face over LAN.');
    }
  }

  return (
    <KeyboardAvoidingView
      style={styles.container}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}
    >
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        <Text style={styles.title}>Bluetooth Control</Text>
        <Text style={styles.subtitle}>
          Direct device setup, offline Home/Away control, Wi-Fi manager, and LAN face registration.
        </Text>

        {!connectedName ? (
          <View style={styles.card}>
            <Text style={styles.cardTitle}>Find nearby RentSecure unit</Text>
            <Text style={styles.muted}>
              Requires a native Development Build on Android/iOS (not Expo Go).
            </Text>
            <Pressable
              style={[styles.primaryBtn, scanning && styles.disabled]}
              onPress={startScan}
              disabled={scanning || connecting}
            >
              {scanning ? (
                <ActivityIndicator color="#FFFFFF" />
              ) : (
                <Text style={styles.primaryBtnText}>Scan Bluetooth Devices</Text>
              )}
            </Pressable>

            {found.map((dev) => (
              <Pressable
                key={dev.id}
                style={styles.foundRow}
                onPress={() => void connectTo(dev)}
                disabled={connecting}
              >
                <View style={{ flex: 1 }}>
                  <Text style={styles.foundName}>{dev.name}</Text>
                  <Text style={styles.muted}>
                    {dev.id} {dev.rssi != null ? `· ${dev.rssi} dBm` : ''}
                  </Text>
                </View>
                <Text style={styles.connectText}>{connecting ? '…' : 'Connect'}</Text>
              </Pressable>
            ))}
          </View>
        ) : (
          <>
            {/* Live Status Card (no battery chip/summary) */}
            <View style={styles.card}>
              <View style={styles.rowBetween}>
                <Text style={styles.cardTitle}>{connectedName}</Text>
                <Pressable onPress={() => void disconnect()}>
                  <Text style={styles.disconnectText}>Disconnect</Text>
                </Pressable>
              </View>

              {status && (
                <>
                  <View style={styles.statusGrid}>
                    <View style={styles.statPill}>
                      <Text style={styles.statLabel}>MODE</Text>
                      <Text style={styles.statVal}>{status.mode ?? 'Unknown'}</Text>
                    </View>
                    <View style={styles.statPill}>
                      <Text style={styles.statLabel}>DOOR</Text>
                      <Text style={styles.statVal}>
                        {status.door_open === null ? 'Unknown' : status.door_open ? 'Open' : 'Closed'}
                      </Text>
                    </View>
                    <View style={styles.statPill}>
                      <Text style={styles.statLabel}>THERMAL</Text>
                      <Text style={styles.statVal}>{status.thermal_ok ? 'Ready' : 'Offline'}</Text>
                    </View>
                    <View style={styles.statPill}>
                      <Text style={styles.statLabel}>FACES</Text>
                      <Text style={styles.statVal}>{status.face_count}</Text>
                    </View>
                  </View>

                  <Text style={styles.muted}>
                    Wi-Fi: {status.wifi_connected ? `${status.ssid} (${status.lan_ip || 'no IP'})` : 'Not connected'}
                    {' · '}FW {status.firmware}
                  </Text>

                  {!status.paired ? (
                    <Pressable
                      style={styles.primaryBtn}
                      onPress={() => void pairOverBle()}
                      disabled={busyAction !== null}
                    >
                      <Text style={styles.primaryBtnText}>
                        {busyAction === 'pairing' ? 'Pairing…' : '1-Tap Pair Device'}
                      </Text>
                    </Pressable>
                  ) : !hasLocalSecret ? (
                    <View style={{ marginTop: 14 }}>
                      <Text style={styles.label}>Enter device secret to unlock BLE controls</Text>
                      <TextInput
                        style={styles.input}
                        value={secretInput}
                        onChangeText={setSecretInput}
                        placeholder="device secret"
                        placeholderTextColor="#94A39B"
                        autoCapitalize="none"
                        secureTextEntry
                      />
                      <Pressable
                        style={styles.primaryBtn}
                        onPress={() => {
                          if (!secretInput.trim()) return;
                          saveDeviceSecret(status.device_id, secretInput.trim());
                          setSecretTick((t) => t + 1);
                          setSecretInput('');
                        }}
                      >
                        <Text style={styles.primaryBtnText}>Save Secret on Phone</Text>
                      </Pressable>
                    </View>
                  ) : (
                    <>
                      <View style={styles.modeBtnRow}>
                        <Pressable
                          style={[
                            styles.modeBtn,
                            status.mode === 'Home' && styles.modeBtnHomeActive,
                          ]}
                          onPress={() => void setOfflineMode('Home')}
                          disabled={busyAction !== null}
                        >
                          <Text style={styles.modeBtnText}>Home (Disarm)</Text>
                        </Pressable>
                        <Pressable
                          style={[
                            styles.modeBtn,
                            status.mode === 'Away' && styles.modeBtnAwayActive,
                          ]}
                          onPress={() => void setOfflineMode('Away')}
                          disabled={busyAction !== null}
                        >
                          <Text style={styles.modeBtnText}>Away (Arm)</Text>
                        </Pressable>
                      </View>
                      <Pressable
                        style={[
                          styles.dangerBtn,
                          {
                            marginTop: 10,
                            backgroundColor: status.alarm_active ? '#B43232' : '#FCE9E3',
                          },
                        ]}
                        onPress={() => void silenceAlarmBle()}
                        disabled={busyAction !== null}
                      >
                        <Text
                          style={[
                            styles.dangerBtnText,
                            { color: status.alarm_active ? '#FFFFFF' : '#B43232' },
                          ]}
                        >
                          {busyAction === 'silence'
                            ? 'Silencing…'
                            : status.alarm_active
                              ? 'ALARM SOUNDING — Silence Buzzer'
                              : 'Silence Buzzer (Stop Alarm)'}
                        </Text>
                      </Pressable>
                    </>
                  )}
                </>
              )}
            </View>

            {/* Wi-Fi Setup over BLE */}
            <View style={styles.card}>
              <View style={styles.rowBetween}>
                <Text style={styles.cardTitle}>Wi-Fi Manager (via BLE)</Text>
                <Pressable onPress={() => void scanWifi()} disabled={busyAction !== null}>
                  <Text style={styles.linkText}>
                    {busyAction === 'wifi_scan' ? 'Scanning…' : 'Scan Wi-Fi'}
                  </Text>
                </Pressable>
              </View>

              {ssids.length > 0 && (
                <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginVertical: 10 }}>
                  <View style={{ flexDirection: 'row', gap: 8 }}>
                    {ssids.map((s) => (
                      <Pressable
                        key={s}
                        onPress={() => setWifiSsid(s)}
                        style={[styles.ssidChip, wifiSsid === s && styles.ssidChipActive]}
                      >
                        <Text
                          style={[styles.ssidChipText, wifiSsid === s && { color: '#FFFFFF' }]}
                        >
                          {s}
                        </Text>
                      </Pressable>
                    ))}
                  </View>
                </ScrollView>
              )}

              <Text style={styles.label}>Wi-Fi SSID</Text>
              <TextInput
                style={styles.input}
                value={wifiSsid}
                onChangeText={setWifiSsid}
                placeholder="Select or type Wi-Fi name"
                placeholderTextColor="#94A39B"
                autoCapitalize="none"
              />

              <Text style={styles.label}>Wi-Fi Password</Text>
              <TextInput
                style={styles.input}
                value={wifiPass}
                onChangeText={setWifiPass}
                placeholder="Wi-Fi password"
                placeholderTextColor="#94A39B"
                secureTextEntry
              />

              <Pressable
                style={[styles.secondaryBtn, busyAction !== null && styles.disabled]}
                onPress={() => void connectWifi()}
                disabled={busyAction !== null}
              >
                <Text style={styles.secondaryBtnText}>
                  {busyAction === 'wifi_connect' ? 'Connecting Pi…' : 'Connect Pi to Wi-Fi'}
                </Text>
              </Pressable>
            </View>

            {/* LAN Face Setup (no internet required) */}
            <View style={styles.card}>
              <Text style={styles.cardTitle}>LAN Face Registration (Offline-Ready)</Text>
              <Text style={styles.muted}>
                Streams live video directly over local Wi-Fi ({status?.lan_ip || 'connect Wi-Fi first'}) without needing internet.
              </Text>

              {lanPreview != null && (lanPhase === 'preview' || lanPhase === 'collecting') && (
                <LanPreviewImage frame={lanPreview} />
              )}

              {lanPhase === 'collecting' && (
                <View style={{ marginTop: 10 }}>
                  <View style={styles.rowBetween}>
                    <Text style={styles.guidance}>{lanGuidance}</Text>
                    <Text style={styles.statVal}>
                      {lanCount} / {TARGET_FACE_COUNT}
                    </Text>
                  </View>
                </View>
              )}

              {lanPhase === 'naming' && (
                <View style={{ marginTop: 12 }}>
                  <Text style={styles.label}>Captured {lanCount} faces · Person&apos;s name</Text>
                  <TextInput
                    style={styles.input}
                    value={lanFaceName}
                    onChangeText={setLanFaceName}
                    placeholder="e.g. Edimar"
                    placeholderTextColor="#94A39B"
                  />
                  <Pressable style={styles.primaryBtn} onPress={() => void confirmLanFaceName()}>
                    <Text style={styles.primaryBtnText}>Save &amp; Train Locally</Text>
                  </Pressable>
                </View>
              )}

              {lanPhase === 'training' && (
                <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10, marginTop: 12 }}>
                  <ActivityIndicator color="#287252" />
                  <Text style={styles.muted}>Training on Pi…</Text>
                </View>
              )}

              {lanPhase === 'idle' && (
                <Pressable
                  style={[styles.primaryBtn, !status?.lan_ip && styles.disabled]}
                  onPress={() => void openLanFacePreview()}
                  disabled={!status?.lan_ip || busyAction !== null}
                >
                  <Text style={styles.primaryBtnText}>Open LAN Live Preview</Text>
                </Pressable>
              )}

              {lanPhase === 'preview' && (
                <Pressable style={styles.primaryBtn} onPress={() => void startLanCapture()}>
                  <Text style={styles.primaryBtnText}>Start Collecting (50 frames)</Text>
                </Pressable>
              )}

              {lanPhase !== 'idle' && lanPhase !== 'training' && (
                <Pressable style={styles.cancelBtn} onPress={() => void cancelLanEnrollment()}>
                  <Text style={styles.cancelText}>Cancel</Text>
                </Pressable>
              )}

              {lanFaces.length > 0 && (
                <View style={{ marginTop: 14 }}>
                  <Text style={styles.label}>On-device registered faces</Text>
                  {lanFaces.map((f) => (
                    <View key={f.name} style={styles.foundRow}>
                      <Text style={styles.foundName}>
                        {f.name} ({f.image_count} imgs)
                      </Text>
                      <Pressable onPress={() => void deleteLanFace(f.name)}>
                        <Text style={styles.disconnectText}>Remove</Text>
                      </Pressable>
                    </View>
                  ))}
                </View>
              )}
            </View>

            {/* Maintenance & Ownership Transfer */}
            <View style={styles.card}>
              <Text style={styles.cardTitle}>Maintenance &amp; Ownership</Text>
              <Pressable
                style={styles.secondaryBtn}
                onPress={() => void testBuzzer()}
                disabled={busyAction !== null}
              >
                <Text style={styles.secondaryBtnText}>Test Buzzer</Text>
              </Pressable>
              <Pressable
                style={styles.dangerBtn}
                onPress={confirmFactoryReset}
                disabled={busyAction !== null}
              >
                <Text style={styles.dangerBtnText}>
                  Transfer Ownership / Factory Reset
                </Text>
              </Pressable>
            </View>
          </>
        )}

        <Pressable style={styles.cancelBtn} onPress={() => router.back()}>
          <Text style={styles.cancelText}>Back to Devices</Text>
        </Pressable>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#F5F7F6' },
  content: { padding: 20, paddingTop: 24, paddingBottom: 40 },
  title: { color: '#153C32', fontSize: 28, fontWeight: '800' },
  subtitle: { color: '#64736D', fontSize: 13, lineHeight: 19, marginTop: 6, marginBottom: 20 },
  card: {
    backgroundColor: '#FFFFFF',
    borderRadius: 18,
    padding: 18,
    borderWidth: 1,
    borderColor: '#E5EBE7',
    marginBottom: 18,
  },
  cardTitle: { color: '#20392F', fontSize: 16, fontWeight: '800', marginBottom: 6 },
  muted: { color: '#78877F', fontSize: 12, lineHeight: 18 },
  rowBetween: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  statusGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginVertical: 12 },
  statPill: {
    flexBasis: '48%',
    backgroundColor: '#F5F7F6',
    borderRadius: 12,
    padding: 10,
    borderWidth: 1,
    borderColor: '#E5EBE7',
  },
  statLabel: { color: '#78877F', fontSize: 10, fontWeight: '800', letterSpacing: 1 },
  statVal: { color: '#20392F', fontSize: 15, fontWeight: '800', marginTop: 3 },
  primaryBtn: {
    backgroundColor: '#287252',
    borderRadius: 12,
    paddingVertical: 13,
    alignItems: 'center',
    marginTop: 12,
  },
  primaryBtnText: { color: '#FFFFFF', fontSize: 14, fontWeight: '800' },
  secondaryBtn: {
    backgroundColor: '#203F35',
    borderRadius: 12,
    paddingVertical: 13,
    alignItems: 'center',
    marginTop: 10,
  },
  secondaryBtnText: { color: '#FFFFFF', fontSize: 14, fontWeight: '800' },
  dangerBtn: {
    backgroundColor: '#FFF5F4',
    borderColor: '#DCA6A6',
    borderWidth: 1,
    borderRadius: 12,
    paddingVertical: 13,
    alignItems: 'center',
    marginTop: 12,
  },
  dangerBtnText: { color: '#A33F3F', fontSize: 14, fontWeight: '800' },
  disabled: { opacity: 0.5 },
  foundRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingVertical: 12,
    borderTopWidth: 1,
    borderTopColor: '#EDF1EE',
    marginTop: 8,
  },
  foundName: { color: '#20392F', fontSize: 14, fontWeight: '700' },
  connectText: { color: '#287252', fontSize: 13, fontWeight: '800' },
  disconnectText: { color: '#C24141', fontSize: 12, fontWeight: '800' },
  linkText: { color: '#287252', fontSize: 13, fontWeight: '800' },
  modeBtnRow: { flexDirection: 'row', gap: 10, marginTop: 14 },
  modeBtn: {
    flex: 1,
    paddingVertical: 12,
    borderRadius: 12,
    alignItems: 'center',
    backgroundColor: '#F5F7F6',
    borderWidth: 2,
    borderColor: '#DDE5DF',
  },
  modeBtnHomeActive: { backgroundColor: '#DDEFE6', borderColor: '#287252' },
  modeBtnAwayActive: { backgroundColor: '#FBE9D5', borderColor: '#C47A22' },
  modeBtnText: { color: '#20392F', fontSize: 13, fontWeight: '800' },
  ssidChip: {
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: 10,
    backgroundColor: '#F5F7F6',
    borderWidth: 1,
    borderColor: '#DDE5DF',
  },
  ssidChipActive: { backgroundColor: '#287252', borderColor: '#287252' },
  ssidChipText: { color: '#20392F', fontSize: 12, fontWeight: '700' },
  label: { color: '#40564B', fontSize: 13, fontWeight: '700', marginTop: 10, marginBottom: 6 },
  input: {
    backgroundColor: '#F7F9F7',
    borderWidth: 1,
    borderColor: '#DDE5DF',
    borderRadius: 11,
    paddingHorizontal: 13,
    paddingVertical: 11,
    fontSize: 14,
    color: '#20392F',
  },
  preview: {
    width: '100%',
    height: 220,
    borderRadius: 12,
    marginTop: 12,
    backgroundColor: '#0F1420',
  },
  guidance: { color: '#93681D', fontSize: 14, fontWeight: '800' },
  cancelBtn: { padding: 12, alignItems: 'center', marginTop: 4 },
  cancelText: { color: '#64736D', fontWeight: '700' },
});

import { Ionicons } from '@expo/vector-icons';
import { router } from 'expo-router';
import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';

import { api } from '@/lib/api';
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
import { useAppTheme, type AppColors } from '@/lib/theme-context';

export default function DeviceBleScreen() {
  const { colors } = useAppTheme();
  const styles = useMemo(() => createStyles(colors), [colors]);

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
      (dev) =>
        setFound((prev) =>
          prev.some((d) => d.id === dev.id) ? prev : [...prev, dev]
        ),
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
      await session.sendCommand(
        'claim',
        { secret: info.secret },
        info.device_id,
        info.secret
      );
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

  return (
    <KeyboardAvoidingView
      style={styles.container}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}
    >
      <ScrollView
        contentContainerStyle={styles.content}
        keyboardShouldPersistTaps="handled"
        showsVerticalScrollIndicator={false}
      >
        <Text style={styles.title}>Bluetooth Control</Text>
        <Text style={styles.subtitle}>
          Direct Bluetooth pairing, offline Home/Away control, Wi-Fi setup &amp;
          ownership transfer.
        </Text>

        {!connectedName ? (
          <View style={styles.card}>
            <View style={styles.cardHeader}>
              <View style={styles.iconBadge}>
                <Ionicons name="bluetooth" size={20} color={colors.primary} />
              </View>
              <View style={{ flex: 1 }}>
                <Text style={styles.cardTitle}>Find nearby RentSecure unit</Text>
                <Text style={styles.muted}>
                  Keep your phone within a few meters of the Raspberry Pi.
                </Text>
              </View>
            </View>

            <Pressable
              style={[styles.primaryBtn, scanning && styles.disabled]}
              onPress={startScan}
              disabled={scanning || connecting}
            >
              {scanning ? (
                <ActivityIndicator color="#FFFFFF" />
              ) : (
                <>
                  <Ionicons name="radio-outline" size={18} color="#FFFFFF" />
                  <Text style={styles.primaryBtnText}>
                    Scan Bluetooth Devices
                  </Text>
                </>
              )}
            </Pressable>

            {found.map((dev) => (
              <Pressable
                key={dev.id}
                style={({ pressed }) => [
                  styles.foundRow,
                  pressed && { opacity: 0.7 },
                ]}
                onPress={() => void connectTo(dev)}
                disabled={connecting}
              >
                <View style={{ flex: 1 }}>
                  <Text style={styles.foundName}>{dev.name}</Text>
                  <Text style={styles.muted}>
                    {dev.id} {dev.rssi != null ? `· ${dev.rssi} dBm` : ''}
                  </Text>
                </View>
                <View style={styles.connectChip}>
                  <Text style={styles.connectText}>
                    {connecting ? 'Connecting…' : 'Connect'}
                  </Text>
                </View>
              </Pressable>
            ))}
          </View>
        ) : (
          <>
            {/* Live Status Card */}
            <View style={styles.card}>
              <View style={styles.rowBetween}>
                <View style={styles.connectedRow}>
                  <View style={styles.liveDot} />
                  <Text style={styles.cardTitle}>{connectedName}</Text>
                </View>
                <Pressable onPress={() => void disconnect()}>
                  <Text style={styles.disconnectText}>Disconnect</Text>
                </Pressable>
              </View>

              {status && (
                <>
                  <View style={styles.statusGrid}>
                    <View style={styles.statPill}>
                      <Text style={styles.statLabel}>MODE</Text>
                      <Text style={styles.statVal}>
                        {status.mode ?? 'Unknown'}
                      </Text>
                    </View>
                    <View style={styles.statPill}>
                      <Text style={styles.statLabel}>DOOR</Text>
                      <Text style={styles.statVal}>
                        {status.door_open === null
                          ? 'Unknown'
                          : status.door_open
                            ? 'Open'
                            : 'Closed'}
                      </Text>
                    </View>
                    <View style={styles.statPill}>
                      <Text style={styles.statLabel}>THERMAL</Text>
                      <Text style={styles.statVal}>
                        {status.thermal_ok ? 'Ready' : 'Offline'}
                      </Text>
                    </View>
                    <View style={styles.statPill}>
                      <Text style={styles.statLabel}>FACES</Text>
                      <Text style={styles.statVal}>{status.face_count}</Text>
                    </View>
                  </View>

                  <Text style={styles.muted}>
                    Wi-Fi:{' '}
                    {status.wifi_connected
                      ? `${status.ssid} (${status.lan_ip || 'no IP'})`
                      : 'Not connected'}
                    {' · '}FW {status.firmware}
                  </Text>

                  {!status.paired ? (
                    <Pressable
                      style={styles.primaryBtn}
                      onPress={() => void pairOverBle()}
                      disabled={busyAction !== null}
                    >
                      <Ionicons name="link-outline" size={18} color="#FFFFFF" />
                      <Text style={styles.primaryBtnText}>
                        {busyAction === 'pairing'
                          ? 'Pairing…'
                          : '1-Tap Pair Device'}
                      </Text>
                    </Pressable>
                  ) : !hasLocalSecret ? (
                    <View style={{ marginTop: 14 }}>
                      <Text style={styles.label}>
                        Enter device secret to unlock BLE controls
                      </Text>
                      <TextInput
                        style={styles.input}
                        value={secretInput}
                        onChangeText={setSecretInput}
                        placeholder="device secret"
                        placeholderTextColor={colors.placeholder}
                        autoCapitalize="none"
                        secureTextEntry
                      />
                      <Pressable
                        style={styles.primaryBtn}
                        onPress={() => {
                          if (!secretInput.trim()) return;
                          saveDeviceSecret(
                            status.device_id,
                            secretInput.trim()
                          );
                          setSecretTick((t) => t + 1);
                          setSecretInput('');
                        }}
                      >
                        <Text style={styles.primaryBtnText}>
                          Save Secret on Phone
                        </Text>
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
                          <Ionicons
                            name="home-outline"
                            size={16}
                            color={
                              status.mode === 'Home'
                                ? colors.primarySoftText
                                : colors.text
                            }
                          />
                          <Text
                            style={[
                              styles.modeBtnText,
                              status.mode === 'Home' && {
                                color: colors.primarySoftText,
                              },
                            ]}
                          >
                            Home (Disarm)
                          </Text>
                        </Pressable>
                        <Pressable
                          style={[
                            styles.modeBtn,
                            status.mode === 'Away' && styles.modeBtnAwayActive,
                          ]}
                          onPress={() => void setOfflineMode('Away')}
                          disabled={busyAction !== null}
                        >
                          <Ionicons
                            name="shield-checkmark-outline"
                            size={16}
                            color={
                              status.mode === 'Away'
                                ? colors.awayText
                                : colors.text
                            }
                          />
                          <Text
                            style={[
                              styles.modeBtnText,
                              status.mode === 'Away' && {
                                color: colors.awayText,
                              },
                            ]}
                          >
                            Away (Arm)
                          </Text>
                        </Pressable>
                      </View>
                      <Pressable
                        style={[
                          styles.dangerBtn,
                          {
                            marginTop: 10,
                            backgroundColor: status.alarm_active
                              ? '#B43232'
                              : colors.dangerSoft,
                            borderColor: status.alarm_active
                              ? '#B43232'
                              : colors.dangerBorder,
                          },
                        ]}
                        onPress={() => void silenceAlarmBle()}
                        disabled={busyAction !== null}
                      >
                        <Ionicons
                          name="volume-mute-outline"
                          size={17}
                          color={status.alarm_active ? '#FFFFFF' : colors.danger}
                        />
                        <Text
                          style={[
                            styles.dangerBtnText,
                            {
                              color: status.alarm_active
                                ? '#FFFFFF'
                                : colors.danger,
                            },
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
                <View style={styles.sectionTitleRow}>
                  <Ionicons name="wifi" size={18} color={colors.primary} />
                  <Text style={styles.cardTitle}>Wi-Fi Manager</Text>
                </View>
                <Pressable
                  onPress={() => void scanWifi()}
                  disabled={busyAction !== null}
                >
                  <Text style={styles.linkText}>
                    {busyAction === 'wifi_scan' ? 'Scanning…' : 'Scan Wi-Fi'}
                  </Text>
                </Pressable>
              </View>

              {ssids.length > 0 && (
                <ScrollView
                  horizontal
                  showsHorizontalScrollIndicator={false}
                  style={{ marginVertical: 10 }}
                >
                  <View style={{ flexDirection: 'row', gap: 8 }}>
                    {ssids.map((s) => (
                      <Pressable
                        key={s}
                        onPress={() => setWifiSsid(s)}
                        style={[
                          styles.ssidChip,
                          wifiSsid === s && styles.ssidChipActive,
                        ]}
                      >
                        <Text
                          style={[
                            styles.ssidChipText,
                            wifiSsid === s && { color: '#FFFFFF' },
                          ]}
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
                placeholderTextColor={colors.placeholder}
                autoCapitalize="none"
              />

              <Text style={styles.label}>Wi-Fi Password</Text>
              <TextInput
                style={styles.input}
                value={wifiPass}
                onChangeText={setWifiPass}
                placeholder="Wi-Fi password"
                placeholderTextColor={colors.placeholder}
                secureTextEntry
              />

              <Pressable
                style={[
                  styles.secondaryBtn,
                  busyAction !== null && styles.disabled,
                ]}
                onPress={() => void connectWifi()}
                disabled={busyAction !== null}
              >
                <Text style={styles.secondaryBtnText}>
                  {busyAction === 'wifi_connect'
                    ? 'Connecting Pi…'
                    : 'Connect Pi to Wi-Fi'}
                </Text>
              </Pressable>
            </View>

            {/* Face Enrollment Pointer */}
            <View style={styles.tipCard}>
              <Ionicons
                name="person-circle-outline"
                size={20}
                color={colors.primary}
              />
              <Text style={styles.tipText}>
                To enroll or remove faces with live camera preview, connect the
                Pi to Wi-Fi above and open{' '}
                <Text
                  style={styles.tipLink}
                  onPress={() => router.push('/devices')}
                >
                  Devices &amp; Faces
                </Text>
                .
              </Text>
            </View>

            {/* Maintenance & Ownership Transfer */}
            <View style={styles.card}>
              <Text style={[styles.cardTitle, { marginBottom: 10 }]}>
                Maintenance &amp; Ownership
              </Text>
              <Pressable
                style={styles.secondaryBtn}
                onPress={() => void testBuzzer()}
                disabled={busyAction !== null}
              >
                <Ionicons
                  name="notifications-outline"
                  size={17}
                  color="#FFFFFF"
                />
                <Text style={styles.secondaryBtnText}>Test Buzzer</Text>
              </Pressable>
              <Pressable
                style={styles.dangerBtn}
                onPress={confirmFactoryReset}
                disabled={busyAction !== null}
              >
                <Ionicons name="refresh-outline" size={17} color={colors.danger} />
                <Text style={styles.dangerBtnText}>
                  Transfer Ownership / Factory Reset
                </Text>
              </Pressable>
            </View>
          </>
        )}

        <Pressable style={styles.cancelBtn} onPress={() => router.back()}>
          <Text style={styles.cancelText}>Back</Text>
        </Pressable>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const createStyles = (c: AppColors) =>
  StyleSheet.create({
    container: { flex: 1, backgroundColor: c.bg },
    content: { padding: 20, paddingTop: 20, paddingBottom: 40 },
    title: {
      color: c.brand,
      fontSize: 28,
      fontWeight: '800',
      letterSpacing: -0.3,
    },
    subtitle: {
      color: c.muted,
      fontSize: 13,
      lineHeight: 19,
      marginTop: 6,
      marginBottom: 20,
    },
    card: {
      backgroundColor: c.card,
      borderRadius: 18,
      padding: 18,
      borderWidth: 1,
      borderColor: c.border,
      marginBottom: 16,
    },
    cardHeader: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 12,
      marginBottom: 6,
    },
    iconBadge: {
      width: 42,
      height: 42,
      borderRadius: 13,
      backgroundColor: c.primarySoft,
      alignItems: 'center',
      justifyContent: 'center',
    },
    cardTitle: { color: c.text, fontSize: 16, fontWeight: '800' },
    sectionTitleRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
    connectedRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
    liveDot: {
      width: 9,
      height: 9,
      borderRadius: 5,
      backgroundColor: c.primary,
    },
    muted: { color: c.muted, fontSize: 12, lineHeight: 18, marginTop: 2 },
    rowBetween: {
      flexDirection: 'row',
      justifyContent: 'space-between',
      alignItems: 'center',
    },
    statusGrid: {
      flexDirection: 'row',
      flexWrap: 'wrap',
      gap: 8,
      marginVertical: 14,
    },
    statPill: {
      flexBasis: '48%',
      backgroundColor: c.cardAlt,
      borderRadius: 12,
      padding: 11,
      borderWidth: 1,
      borderColor: c.border,
    },
    statLabel: {
      color: c.muted,
      fontSize: 10,
      fontWeight: '800',
      letterSpacing: 1,
    },
    statVal: {
      color: c.text,
      fontSize: 15,
      fontWeight: '800',
      marginTop: 3,
    },
    primaryBtn: {
      backgroundColor: c.primary,
      borderRadius: 12,
      paddingVertical: 13,
      flexDirection: 'row',
      gap: 8,
      alignItems: 'center',
      justifyContent: 'center',
      marginTop: 12,
    },
    primaryBtnText: { color: '#FFFFFF', fontSize: 14, fontWeight: '800' },
    secondaryBtn: {
      backgroundColor: c.primaryDark,
      borderRadius: 12,
      paddingVertical: 13,
      flexDirection: 'row',
      gap: 8,
      alignItems: 'center',
      justifyContent: 'center',
      marginTop: 10,
    },
    secondaryBtnText: { color: '#FFFFFF', fontSize: 14, fontWeight: '800' },
    dangerBtn: {
      backgroundColor: c.dangerSoft,
      borderColor: c.dangerBorder,
      borderWidth: 1,
      borderRadius: 12,
      paddingVertical: 13,
      flexDirection: 'row',
      gap: 8,
      alignItems: 'center',
      justifyContent: 'center',
      marginTop: 12,
    },
    dangerBtnText: { color: c.danger, fontSize: 14, fontWeight: '800' },
    disabled: { opacity: 0.5 },
    foundRow: {
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
      paddingVertical: 12,
      borderTopWidth: 1,
      borderTopColor: c.divider,
      marginTop: 10,
    },
    foundName: { color: c.text, fontSize: 14, fontWeight: '700' },
    connectChip: {
      backgroundColor: c.primarySoft,
      paddingHorizontal: 11,
      paddingVertical: 6,
      borderRadius: 9,
    },
    connectText: {
      color: c.primarySoftText,
      fontSize: 12,
      fontWeight: '800',
    },
    disconnectText: { color: c.danger, fontSize: 12, fontWeight: '800' },
    linkText: { color: c.primary, fontSize: 13, fontWeight: '800' },
    modeBtnRow: { flexDirection: 'row', gap: 10, marginTop: 14 },
    modeBtn: {
      flex: 1,
      paddingVertical: 12,
      borderRadius: 12,
      flexDirection: 'row',
      gap: 6,
      alignItems: 'center',
      justifyContent: 'center',
      backgroundColor: c.cardAlt,
      borderWidth: 2,
      borderColor: c.border,
    },
    modeBtnHomeActive: {
      backgroundColor: c.primarySoft,
      borderColor: c.primary,
    },
    modeBtnAwayActive: {
      backgroundColor: c.awaySoft,
      borderColor: c.awayBorder,
    },
    modeBtnText: { color: c.text, fontSize: 13, fontWeight: '800' },
    ssidChip: {
      paddingHorizontal: 12,
      paddingVertical: 8,
      borderRadius: 10,
      backgroundColor: c.cardAlt,
      borderWidth: 1,
      borderColor: c.border,
    },
    ssidChipActive: { backgroundColor: c.primary, borderColor: c.primary },
    ssidChipText: { color: c.text, fontSize: 12, fontWeight: '700' },
    label: {
      color: c.textSecondary,
      fontSize: 13,
      fontWeight: '700',
      marginTop: 12,
      marginBottom: 6,
    },
    input: {
      backgroundColor: c.inputBg,
      borderWidth: 1,
      borderColor: c.inputBorder,
      borderRadius: 11,
      paddingHorizontal: 13,
      paddingVertical: 11,
      fontSize: 14,
      color: c.text,
    },
    tipCard: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 10,
      backgroundColor: c.card,
      borderWidth: 1,
      borderColor: c.border,
      borderRadius: 14,
      padding: 14,
      marginBottom: 16,
    },
    tipText: {
      flex: 1,
      color: c.textSecondary,
      fontSize: 12,
      lineHeight: 18,
    },
    tipLink: {
      color: c.primary,
      fontWeight: '800',
    },
    cancelBtn: { padding: 12, alignItems: 'center', marginTop: 4 },
    cancelText: { color: c.muted, fontWeight: '700' },
  });

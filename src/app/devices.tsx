import { router, useFocusEffect, type Href } from 'expo-router';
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
import { CameraView, useCameraPermissions } from 'expo-camera';

import { api, facePreviewWsUrl, type Device, type FaceProfile } from '@/lib/api';
import { getAccessToken } from '@/lib/auth';
import { saveDeviceSecret } from '@/lib/device-secrets';

const GUIDANCE = ['Look straight', 'Turn left', 'Turn right', 'Look up', 'Look down'];
const TARGET_FACE_COUNT = 50;

const FacePreviewImage = memo(function FacePreviewImage({
  frame,
  style,
}: {
  frame: string;
  style: object;
}) {
  return (
    <Image
      source={{ uri: `data:image/jpeg;base64,${frame}` }}
      style={style}
      fadeDuration={0}
    />
  );
});

function faceStatusInfo(
  status: string | null,
  label?: string | null
): { label: string; color: string } {
  switch (status) {
    case 'trained':
      return {
        label: label ? `Face trained (${label})` : 'Face trained',
        color: '#287252',
      };
    case 'training':
      return { label: 'Training model…', color: '#93681D' };
    case 'collected':
      return { label: 'Ready to name', color: '#93681D' };
    case 'in_progress':
      return { label: 'Capturing…', color: '#93681D' };
    case 'capturing':
      return { label: 'Starting capture…', color: '#93681D' };
    case 'pending':
      return { label: 'Preview…', color: '#93681D' };
    case 'failed':
      return { label: 'Enrollment failed', color: '#C24141' };
    default:
      return { label: 'Face not enrolled', color: '#78877F' };
  }
}

export default function DevicesScreen() {
  const [devices, setDevices] = useState<Device[]>([]);
  const [deviceId, setDeviceId] = useState('');
  const [secret, setSecret] = useState('');
  const [name, setName] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [permission, requestPermission] = useCameraPermissions();
  const [preview, setPreview] = useState<string | null>(null);
  const [phase, setPhase] = useState<
    'idle' | 'preview' | 'collecting' | 'naming' | 'training'
  >('idle');
  const [guidance, setGuidance] = useState('');
  const [capturedCount, setCapturedCount] = useState(0);
  const [faceName, setFaceName] = useState('');
  const [submittingName, setSubmittingName] = useState(false);
  const lastPreviewAtRef = useRef<string | null>(null);
  const phaseRef = useRef(phase);

  useEffect(() => {
    phaseRef.current = phase;
  }, [phase]);

  useEffect(() => {
    return () => {
      // Release the Pi camera immediately if user leaves Register Face preview without Cancel
      if (phaseRef.current === 'preview') {
        void api.cancelFaceEnrollment().catch(() => {});
      }
    };
  }, []);

  const loadDevices = useCallback(async () => {
    try {
      const list = await api.getDevices();
      setDevices(list);
      const primary = list[0];
      if (primary) {
        if (primary.face_status === 'collected') {
          setCapturedCount(primary.face_image_count ?? 0);
          setPhase('naming');
        } else if (primary.face_status === 'training') {
          setCapturedCount(primary.face_image_count ?? 0);
          if (primary.face_label) setFaceName(primary.face_label);
          setPhase('training');
        }
      }
    } catch (e) {
      Alert.alert(
        'Error',
        e instanceof Error ? e.message : 'Could not load devices.'
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useFocusEffect(
    useCallback(() => {
      loadDevices();
    }, [loadDevices])
  );

  async function addDevice() {
    if (saving) return;
    if (!deviceId.trim() || !secret.trim()) {
      Alert.alert(
        'Required Fields',
        'Enter the device ID and secret shown on your Pi.'
      );
      return;
    }
    setSaving(true);
    try {
      await api.registerDevice(deviceId.trim(), secret.trim(), name.trim());
      saveDeviceSecret(deviceId.trim(), secret.trim());
      setDeviceId('');
      setSecret('');
      setName('');
      await loadDevices();
      Alert.alert('Success', 'Device registered to your account.');
    } catch (e) {
      Alert.alert(
        'Error',
        e instanceof Error ? e.message : 'Could not register the device.'
      );
    } finally {
      setSaving(false);
    }
  }

  function removeDevice(device: Device) {
    Alert.alert(
      'Remove Device',
      `Remove ${device.name || device.device_id}?`,
      [
        { text: 'Cancel', style: 'cancel' },
        {
          text: 'Remove',
          style: 'destructive',
          onPress: async () => {
            try {
              await api.deleteDevice(device.device_id);
              await loadDevices();
            } catch (e) {
              Alert.alert(
                'Error',
                e instanceof Error ? e.message : 'Could not remove the device.'
              );
            }
          },
        },
      ]
    );
  }

  async function startScan() {
    if (!permission?.granted) {
      const result = await requestPermission();
      if (!result.granted) {
        Alert.alert(
          'Camera needed',
          'Allow camera access to scan the pairing QR code.'
        );
        return;
      }
    }
    setScanning(true);
  }

  function onBarcodeScanned({ data }: { data: string }) {
    setScanning(false);
    try {
      const parsed = JSON.parse(data);
      if (parsed.device_id && parsed.secret) {
        setDeviceId(String(parsed.device_id));
        setSecret(String(parsed.secret));
        Alert.alert('Code scanned', 'Device ID and secret filled in.');
      } else {
        Alert.alert(
          'Not a pairing code',
          'This QR is not a RentSecure device code.'
        );
      }
    } catch {
      Alert.alert('Invalid QR', 'Could not read this QR code.');
    }
  }

  async function startPreview() {
    try {
      await api.startFaceEnrollment();
      lastPreviewAtRef.current = null;
      setCapturedCount(0);
      setFaceName('');
      setPhase('preview');
      setPreview(null);
      setGuidance('');
    } catch (e) {
      Alert.alert(
        'Error',
        e instanceof Error ? e.message : 'Could not start face enrollment.'
      );
    }
  }

  async function startCollection() {
    try {
      await api.startFaceCollection();
      setCapturedCount(0);
      setPhase('collecting');
      setGuidance(GUIDANCE[0]);
    } catch (e) {
      Alert.alert(
        'Error',
        e instanceof Error ? e.message : 'Could not start collection.'
      );
    }
  }

  async function confirmFaceName() {
    const clean = faceName.trim();
    if (!clean) {
      Alert.alert('Name required', 'Enter a name for this face before training.');
      return;
    }
    setSubmittingName(true);
    try {
      await api.confirmFaceEnrollment(clean);
      setPhase('training');
    } catch (e) {
      Alert.alert(
        'Error',
        e instanceof Error ? e.message : 'Could not start model training.'
      );
    } finally {
      setSubmittingName(false);
    }
  }

  async function cancelEnrollment() {
    try {
      await api.cancelFaceEnrollment();
    } catch {}
    setPhase('idle');
    setPreview(null);
    setGuidance('');
    setCapturedCount(0);
    await loadDevices();
  }

  function removeRegisteredFace(face: FaceProfile) {
    Alert.alert(
      'Remove Face',
      `Remove ${face.name} from registered faces? The Pi will retrain without this person.`,
      [
        { text: 'Cancel', style: 'cancel' },
        {
          text: 'Remove',
          style: 'destructive',
          onPress: async () => {
            try {
              await api.deleteRegisteredFace(face.name);
              await loadDevices();
            } catch (e) {
              Alert.alert(
                'Error',
                e instanceof Error ? e.message : 'Could not remove face.'
              );
            }
          },
        },
      ]
    );
  }

  const registeredFaces = devices.flatMap((d) => d.registered_faces ?? []);

  useEffect(() => {
    if (phase !== 'preview' && phase !== 'collecting') return;
    let active = true;
    let ws: WebSocket | null = null;
    let pollingStarted = false;

    async function pollPreview() {
      if (pollingStarted) return;
      pollingStarted = true;
      while (active) {
        try {
          const p = await api.getFacePreview(lastPreviewAtRef.current);
          if (!active) break;
          if (!p.unchanged && p.frame) {
            setPreview(p.frame);
            if (p.updated_at) lastPreviewAtRef.current = p.updated_at;
          }
        } catch {}
        await new Promise((resolve) => setTimeout(resolve, 60));
      }
    }

    const token = getAccessToken();
    if (token && typeof WebSocket !== 'undefined') {
      try {
        ws = new WebSocket(facePreviewWsUrl(token));
        ws.onmessage = (event) => {
          if (!active) return;
          try {
            const msg = JSON.parse(String(event.data));
            if (msg?.frame) {
              setPreview(msg.frame);
              if (msg.updated_at) lastPreviewAtRef.current = msg.updated_at;
            }
          } catch {}
        };
        ws.onerror = () => {
          if (active) void pollPreview();
        };
        ws.onclose = () => {
          if (active) void pollPreview();
        };
      } catch {
        void pollPreview();
      }
    } else {
      void pollPreview();
    }

    return () => {
      active = false;
      if (ws) {
        try {
          ws.close();
        } catch {}
      }
    };
  }, [phase]);

  useEffect(() => {
    if (phase !== 'collecting' && phase !== 'training') return;
    let i = 0;
    let active = true;
    const timer = setInterval(async () => {
      if (phase === 'collecting') {
        setGuidance(GUIDANCE[Math.floor(i / 2) % GUIDANCE.length]);
        i++;
      }
      try {
        const list = await api.getDevices();
        if (!active) return;
        setDevices(list);
        const d = list[0];
        if (!d) return;
        if (d.face_image_count != null) {
          setCapturedCount(d.face_image_count);
        }
        if (phase === 'collecting' && d.face_status === 'collected') {
          setPhase('naming');
          setPreview(null);
          setGuidance('');
        } else if (d.face_status === 'trained') {
          setPhase('idle');
          setPreview(null);
          setGuidance('');
          Alert.alert(
            'Face Registered',
            `${d.face_label || 'Face'} trained with ${d.face_image_count ?? 0} images.`
          );
        } else if (d.face_status === 'failed') {
          setPhase('idle');
          setPreview(null);
          setGuidance('');
          Alert.alert(
            'Capture Failed',
            'Not enough clear face frames were detected. Try again in better light.'
          );
        }
      } catch {}
    }, 800);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [phase]);

  return (
    <KeyboardAvoidingView
      style={styles.container}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}
    >
      <ScrollView
        contentContainerStyle={styles.content}
        keyboardShouldPersistTaps="handled"
      >
        <Text style={styles.title}>Devices</Text>
        <Text style={styles.subtitle}>
          Bind your Raspberry Pi security device to this account.
        </Text>

        <Pressable
          style={[styles.dashboardButton, { marginTop: 0, marginBottom: 18 }]}
          onPress={() => router.push('/device-ble' as Href)}
        >
          <Text style={styles.dashboardButtonText}>
            Bluetooth Setup &amp; Offline Control (BLE)
          </Text>
        </Pressable>

        <View style={styles.faceNoteCard}>
          <Text style={styles.faceNoteTitle}>Register a face</Text>
          <Text style={styles.faceNoteText}>
            {phase === 'idle'
              ? 'Tap "Register face" for a live preview, capture 50 frames, then name the person.'
              : phase === 'preview'
                ? 'Position the face in the preview, then tap "Start collecting".'
                : phase === 'collecting'
                  ? 'Slowly look straight, left, right, up, and down while frames are captured.'
                  : phase === 'naming'
                    ? `Collected ${capturedCount} face frames. Enter the person's name to train the model.`
                    : `Training model for ${faceName || 'person'}…`}
          </Text>
          {preview != null && (phase === 'preview' || phase === 'collecting') && (
            <FacePreviewImage frame={preview} style={styles.preview} />
          )}
          {phase === 'collecting' && (
            <View style={styles.progressWrap}>
              <View style={styles.progressHeader}>
                <Text style={styles.guidance}>{guidance}</Text>
                <Text style={styles.countBadge}>
                  {capturedCount} / {TARGET_FACE_COUNT}
                </Text>
              </View>
              <View style={styles.progressTrack}>
                <View
                  style={[
                    styles.progressFill,
                    {
                      width: `${Math.min(
                        100,
                        Math.round((capturedCount / TARGET_FACE_COUNT) * 100)
                      )}%`,
                    },
                  ]}
                />
              </View>
            </View>
          )}
          {phase === 'naming' && (
            <View style={styles.nameBox}>
              <Text style={styles.label}>Person&apos;s name</Text>
              <TextInput
                style={styles.input}
                value={faceName}
                onChangeText={setFaceName}
                placeholder="e.g. Edimar (Owner)"
                placeholderTextColor="#94A39B"
                autoCapitalize="words"
                maxLength={60}
              />
              <Pressable
                style={[styles.dashboardButton, submittingName && styles.disabled]}
                onPress={confirmFaceName}
                disabled={submittingName}
              >
                {submittingName ? (
                  <ActivityIndicator color="#FFFFFF" />
                ) : (
                  <Text style={styles.dashboardButtonText}>Save &amp; Train Model</Text>
                )}
              </Pressable>
            </View>
          )}
          {phase === 'training' && (
            <View style={styles.trainingRow}>
              <ActivityIndicator color="#287252" />
              <Text style={styles.trainingText}>
                Training on Pi ({capturedCount} faces)…
              </Text>
            </View>
          )}
          {phase === 'idle' && (
            <Pressable style={styles.dashboardButton} onPress={startPreview}>
              <Text style={styles.dashboardButtonText}>Register face</Text>
            </Pressable>
          )}
          {phase === 'preview' && (
            <Pressable style={styles.dashboardButton} onPress={startCollection}>
              <Text style={styles.dashboardButtonText}>Start collecting</Text>
            </Pressable>
          )}
          {phase !== 'idle' && phase !== 'training' && (
            <Pressable style={styles.cancelButton} onPress={cancelEnrollment}>
              <Text style={styles.cancelText}>Cancel</Text>
            </Pressable>
          )}
        </View>

        <Text style={styles.sectionTitle}>Registered faces</Text>

        {loading ? (
          <ActivityIndicator color="#287252" style={{ marginBottom: 20 }} />
        ) : registeredFaces.length === 0 ? (
          <View style={[styles.emptyCard, { marginBottom: 24 }]}>
            <Text style={styles.emptyTitle}>No faces registered yet</Text>
            <Text style={styles.emptyText}>
              Use &ldquo;Register face&rdquo; above to enroll an authorized person.
            </Text>
          </View>
        ) : (
          <View style={{ marginBottom: 24 }}>
            {registeredFaces.map((face) => (
              <View key={face.name} style={styles.deviceCard}>
                <View style={styles.faceAvatar}>
                  <Text style={styles.faceAvatarText}>
                    {face.name.charAt(0).toUpperCase()}
                  </Text>
                </View>
                <View style={styles.deviceInfo}>
                  <Text style={styles.deviceName}>{face.name}</Text>
                  <Text style={styles.deviceId}>
                    {face.image_count} face image{face.image_count === 1 ? '' : 's'}
                  </Text>
                </View>
                <Pressable onPress={() => removeRegisteredFace(face)}>
                  <Text style={styles.removeText}>Remove</Text>
                </Pressable>
              </View>
            ))}
          </View>
        )}

        <View style={styles.infoCard}>
          <Text style={styles.infoTitle}>How to pair your device</Text>
          <Text style={styles.infoText}>
            During Wi-Fi setup, the Pi shows a pairing QR code. Tap &ldquo;Scan QR&rdquo;
            below and point your camera at it. You can also enter the device ID
            and secret manually (run python3 device_identity.py on the Pi).
          </Text>
        </View>

        <View style={styles.formCard}>
          <Text style={styles.formTitle}>Register a device</Text>

          <Pressable
            style={[styles.scanButton, scanning && styles.disabled]}
            onPress={startScan}
            disabled={scanning}
          >
            <Text style={styles.scanButtonText}>
              {scanning ? 'Point camera at the QR…' : 'Scan QR Code'}
            </Text>
          </Pressable>

          {scanning && (
            <View style={styles.cameraWrap}>
              <CameraView
                style={styles.camera}
                barcodeScannerSettings={{ barcodeTypes: ['qr'] }}
                onBarcodeScanned={onBarcodeScanned}
              />
              <Pressable
                style={styles.cancelButton}
                onPress={() => setScanning(false)}
              >
                <Text style={styles.cancelText}>Cancel</Text>
              </Pressable>
            </View>
          )}

          <Text style={styles.label}>Device ID</Text>
          <TextInput
            style={styles.input}
            value={deviceId}
            onChangeText={setDeviceId}
            placeholder="e.g. 3f8a1c…"
            placeholderTextColor="#94A39B"
            autoCapitalize="none"
            autoCorrect={false}
          />

          <Text style={styles.label}>Secret</Text>
          <TextInput
            style={styles.input}
            value={secret}
            onChangeText={setSecret}
            placeholder="device secret"
            placeholderTextColor="#94A39B"
            autoCapitalize="none"
            autoCorrect={false}
            secureTextEntry
          />

          <Text style={styles.label}>Name (optional)</Text>
          <TextInput
            style={styles.input}
            value={name}
            onChangeText={setName}
            placeholder="Front door"
            placeholderTextColor="#94A39B"
            autoCapitalize="words"
          />

          <Pressable
            style={[styles.button, saving && styles.disabled]}
            onPress={addDevice}
            disabled={saving}
          >
            {saving ? (
              <ActivityIndicator color="#FFFFFF" />
            ) : (
              <Text style={styles.buttonText}>Register Device</Text>
            )}
          </Pressable>
        </View>

        <Text style={styles.sectionTitle}>Registered devices</Text>

        {loading ? (
          <ActivityIndicator color="#287252" style={{ marginTop: 20 }} />
        ) : devices.length === 0 ? (
          <View style={styles.emptyCard}>
            <Text style={styles.emptyTitle}>No devices yet</Text>
            <Text style={styles.emptyText}>
              Register your Pi above to get started.
            </Text>
          </View>
        ) : (
          devices.map((device) => {
            const info = faceStatusInfo(device.face_status, device.face_label);
            return (
              <View key={device.device_id} style={styles.deviceCard}>
                <View style={styles.deviceInfo}>
                  <Text style={styles.deviceName}>
                    {device.name || device.device_id}
                  </Text>
                  <Text style={styles.deviceId}>{device.device_id}</Text>
                  <View
                    style={[
                      styles.faceBadge,
                      { backgroundColor: info.color + '18' },
                    ]}
                  >
                    <Text style={[styles.faceBadgeText, { color: info.color }]}>
                      {info.label}
                      {device.face_image_count != null
                        ? ` · ${device.face_image_count} face${
                            device.face_image_count === 1 ? '' : 's'
                          }`
                        : ''}
                    </Text>
                  </View>
                </View>
                <Pressable onPress={() => removeDevice(device)}>
                  <Text style={styles.removeText}>Remove</Text>
                </Pressable>
              </View>
            );
          })
        )}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#F5F7F6',
  },
  content: {
    padding: 20,
    paddingTop: 56,
    paddingBottom: 40,
  },
  title: {
    color: '#153C32',
    fontSize: 30,
    fontWeight: '800',
  },
  subtitle: {
    color: '#78877F',
    fontSize: 13,
    lineHeight: 20,
    marginTop: 8,
    marginBottom: 22,
  },
  infoCard: {
    backgroundColor: '#203F35',
    borderRadius: 16,
    padding: 17,
    marginBottom: 20,
  },
  infoTitle: {
    color: '#FFFFFF',
    fontSize: 15,
    fontWeight: '800',
    marginBottom: 8,
  },
  infoText: {
    color: '#D2E1D9',
    fontSize: 12,
    lineHeight: 19,
  },
  faceNoteCard: {
    backgroundColor: '#FFF3D8',
    borderRadius: 14,
    padding: 14,
    marginBottom: 20,
  },
  faceNoteTitle: {
    color: '#93681D',
    fontSize: 14,
    fontWeight: '800',
    marginBottom: 6,
  },
  faceNoteText: {
    color: '#795F32',
    fontSize: 12,
    lineHeight: 19,
  },
  dashboardButton: {
    backgroundColor: '#287252',
    borderRadius: 10,
    paddingVertical: 11,
    alignItems: 'center',
    marginTop: 12,
  },
  dashboardButtonText: {
    color: '#FFFFFF',
    fontSize: 13,
    fontWeight: '800',
  },
  preview: {
    width: '100%',
    height: 240,
    borderRadius: 12,
    marginTop: 12,
    backgroundColor: '#0F1420',
  },
  guidance: {
    color: '#93681D',
    fontSize: 15,
    fontWeight: '800',
  },
  progressWrap: {
    marginTop: 12,
  },
  progressHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 8,
  },
  countBadge: {
    color: '#20392F',
    fontSize: 14,
    fontWeight: '800',
  },
  progressTrack: {
    height: 8,
    borderRadius: 6,
    backgroundColor: '#EBD9B0',
    overflow: 'hidden',
  },
  progressFill: {
    height: 8,
    borderRadius: 6,
    backgroundColor: '#287252',
  },
  nameBox: {
    marginTop: 12,
  },
  trainingRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    marginTop: 12,
  },
  trainingText: {
    color: '#20392F',
    fontSize: 13,
    fontWeight: '700',
  },
  faceAvatar: {
    width: 40,
    height: 40,
    borderRadius: 13,
    backgroundColor: '#DDEFE6',
    alignItems: 'center',
    justifyContent: 'center',
    marginRight: 12,
  },
  faceAvatarText: {
    color: '#245B45',
    fontSize: 16,
    fontWeight: '800',
  },
  formCard: {
    backgroundColor: '#FFFFFF',
    borderRadius: 18,
    padding: 18,
    borderWidth: 1,
    borderColor: '#E5EBE7',
    marginBottom: 26,
  },
  formTitle: {
    fontSize: 18,
    fontWeight: '800',
    color: '#20392F',
    marginBottom: 18,
  },
  label: {
    fontSize: 13,
    fontWeight: '700',
    color: '#40564B',
    marginBottom: 7,
  },
  input: {
    backgroundColor: '#F7F9F7',
    borderWidth: 1,
    borderColor: '#DDE5DF',
    borderRadius: 11,
    paddingHorizontal: 13,
    paddingVertical: 12,
    fontSize: 14,
    color: '#20392F',
    marginBottom: 16,
  },
  button: {
    backgroundColor: '#203F35',
    padding: 15,
    borderRadius: 12,
    alignItems: 'center',
    marginTop: 3,
  },
  disabled: {
    opacity: 0.6,
  },
  buttonText: {
    color: '#FFFFFF',
    fontSize: 14,
    fontWeight: '800',
  },
  sectionTitle: {
    color: '#20392F',
    fontSize: 17,
    fontWeight: '800',
    marginBottom: 12,
  },
  emptyCard: {
    backgroundColor: '#FFFFFF',
    padding: 24,
    borderRadius: 16,
    alignItems: 'center',
    borderWidth: 1,
    borderColor: '#E5EBE7',
  },
  emptyTitle: {
    fontSize: 15,
    fontWeight: '800',
    color: '#20392F',
  },
  emptyText: {
    color: '#78877F',
    fontSize: 12,
    marginTop: 6,
    textAlign: 'center',
  },
  deviceCard: {
    backgroundColor: '#FFFFFF',
    borderRadius: 15,
    padding: 14,
    marginBottom: 11,
    flexDirection: 'row',
    alignItems: 'center',
    borderWidth: 1,
    borderColor: '#E5EBE7',
  },
  deviceInfo: {
    flex: 1,
  },
  deviceName: {
    color: '#20392F',
    fontSize: 14,
    fontWeight: '800',
  },
  deviceId: {
    color: '#78877F',
    fontSize: 12,
    marginTop: 4,
  },
  faceBadge: {
    alignSelf: 'flex-start',
    borderRadius: 8,
    paddingHorizontal: 8,
    paddingVertical: 4,
    marginTop: 8,
  },
  faceBadgeText: {
    fontSize: 11,
    fontWeight: '700',
  },
  removeText: {
    color: '#C24141',
    fontSize: 12,
    fontWeight: '700',
    marginLeft: 8,
  },
  scanButton: {
    backgroundColor: '#287252',
    padding: 13,
    borderRadius: 12,
    alignItems: 'center',
    marginBottom: 16,
  },
  scanButtonText: {
    color: '#FFFFFF',
    fontSize: 14,
    fontWeight: '800',
  },
  cameraWrap: {
    marginBottom: 16,
  },
  camera: {
    width: '100%',
    height: 260,
    borderRadius: 12,
    overflow: 'hidden',
    backgroundColor: '#0F1420',
  },
  cancelButton: {
    padding: 12,
    alignItems: 'center',
  },
  cancelText: {
    color: '#64736D',
    fontWeight: '700',
  },
});

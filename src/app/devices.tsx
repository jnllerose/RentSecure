import { Ionicons } from '@expo/vector-icons';
import { router, useFocusEffect, type Href } from 'expo-router';
import { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react';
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

import {
  api,
  facePreviewWsUrl,
  type Device,
  type FaceProfile,
} from '@/lib/api';
import { getAccessToken } from '@/lib/auth';
import { saveDeviceSecret } from '@/lib/device-secrets';
import { useAppTheme, type AppColors } from '@/lib/theme-context';

const GUIDANCE = [
  'Look straight',
  'Turn left',
  'Turn right',
  'Look up',
  'Look down',
];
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
  colors: AppColors,
  label?: string | null
): { label: string; color: string } {
  switch (status) {
    case 'trained':
      return {
        label: label ? `Face trained (${label})` : 'Face trained',
        color: colors.primary,
      };
    case 'training':
      return { label: 'Training model…', color: colors.warningText };
    case 'collected':
      return { label: 'Ready to name', color: colors.warningText };
    case 'in_progress':
      return { label: 'Capturing…', color: colors.warningText };
    case 'capturing':
      return { label: 'Starting capture…', color: colors.warningText };
    case 'pending':
      return { label: 'Preview…', color: colors.warningText };
    case 'failed':
      return { label: 'Enrollment failed', color: colors.danger };
    default:
      return { label: 'Face not enrolled', color: colors.muted };
  }
}

export default function DevicesScreen() {
  const { colors } = useAppTheme();
  const styles = useMemo(() => createStyles(colors), [colors]);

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
      void loadDevices();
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
    Alert.alert('Remove Device', `Remove ${device.name || device.device_id}?`, [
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
    ]);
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
      Alert.alert(
        'Name required',
        'Enter a name for this face before training.'
      );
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
        showsVerticalScrollIndicator={false}
      >
        <Text style={styles.title}>Devices &amp; Faces</Text>
        <Text style={styles.subtitle}>
          Enroll authorized faces and manage your paired Raspberry Pi.
        </Text>

        <Pressable
          style={[styles.dashboardButton, { marginTop: 0, marginBottom: 18 }]}
          onPress={() => router.push('/device-ble' as Href)}
        >
          <Ionicons name="bluetooth" size={17} color="#FFFFFF" />
          <Text style={styles.dashboardButtonText}>
            Bluetooth Setup &amp; Wi-Fi Control
          </Text>
        </Pressable>

        {/* Face Enrollment Card */}
        <View style={styles.faceNoteCard}>
          <View style={styles.faceCardHeader}>
            <Ionicons
              name="person-add-outline"
              size={18}
              color={colors.warningText}
            />
            <Text style={styles.faceNoteTitle}>Register a Face</Text>
          </View>
          <Text style={styles.faceNoteText}>
            {phase === 'idle'
              ? 'Keep your device in Home Mode, tap "Register face" for live preview, capture 50 frames, then name the person.'
              : phase === 'preview'
                ? 'Position your face clearly in the frame, then tap "Start collecting".'
                : phase === 'collecting'
                  ? 'Slowly look straight, left, right, up, and down while frames are captured.'
                  : phase === 'naming'
                    ? `Collected ${capturedCount} face frames. Enter the person's name to train the model.`
                    : `Training neural face model for ${faceName || 'person'}…`}
          </Text>

          {phase === 'preview' && preview == null && (
            <View style={styles.previewWaiting}>
              <ActivityIndicator color={colors.primary} />
              <Text style={styles.previewWaitingText}>
                Waiting for live camera stream (requires Home Mode)…
              </Text>
            </View>
          )}

          {preview != null &&
            (phase === 'preview' || phase === 'collecting') && (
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
                placeholder="e.g. Edimar"
                placeholderTextColor={colors.placeholder}
                autoCapitalize="words"
                maxLength={60}
              />
              <Pressable
                style={[
                  styles.dashboardButton,
                  submittingName && styles.disabled,
                ]}
                onPress={confirmFaceName}
                disabled={submittingName}
              >
                {submittingName ? (
                  <ActivityIndicator color="#FFFFFF" />
                ) : (
                  <Text style={styles.dashboardButtonText}>
                    Save &amp; Train Model
                  </Text>
                )}
              </Pressable>
            </View>
          )}

          {phase === 'training' && (
            <View style={styles.trainingRow}>
              <ActivityIndicator color={colors.primary} />
              <Text style={styles.trainingText}>
                Training on Pi ({capturedCount} faces)…
              </Text>
            </View>
          )}

          {phase === 'idle' && (
            <Pressable style={styles.dashboardButton} onPress={startPreview}>
              <Ionicons name="camera-outline" size={17} color="#FFFFFF" />
              <Text style={styles.dashboardButtonText}>Register Face</Text>
            </Pressable>
          )}

          {phase === 'preview' && (
            <Pressable style={styles.dashboardButton} onPress={startCollection}>
              <Text style={styles.dashboardButtonText}>Start Collecting</Text>
            </Pressable>
          )}

          {phase !== 'idle' && phase !== 'training' && (
            <Pressable style={styles.cancelButton} onPress={cancelEnrollment}>
              <Text style={styles.cancelText}>Cancel</Text>
            </Pressable>
          )}
        </View>

        <Text style={styles.sectionTitle}>Registered Faces</Text>

        {loading ? (
          <ActivityIndicator color={colors.primary} style={{ marginBottom: 20 }} />
        ) : registeredFaces.length === 0 ? (
          <View style={[styles.emptyCard, { marginBottom: 22 }]}>
            <Text style={styles.emptyTitle}>No faces registered yet</Text>
            <Text style={styles.emptyText}>
              Use &ldquo;Register Face&rdquo; above to enroll an authorized
              person.
            </Text>
          </View>
        ) : (
          <View style={{ marginBottom: 22 }}>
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
                    {face.image_count} face image
                    {face.image_count === 1 ? '' : 's'}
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
            Use Bluetooth Setup above for 1-tap pairing, or scan a device QR
            code / enter its ID and secret below.
          </Text>
        </View>

        <View style={styles.formCard}>
          <Text style={styles.formTitle}>Pair via QR or Manual Entry</Text>

          <Pressable
            style={[styles.scanButton, scanning && styles.disabled]}
            onPress={startScan}
            disabled={scanning}
          >
            <Ionicons name="qr-code-outline" size={17} color="#FFFFFF" />
            <Text style={styles.scanButtonText}>
              {scanning ? 'Point camera at QR…' : 'Scan QR Code'}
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
            placeholderTextColor={colors.placeholder}
            autoCapitalize="none"
            autoCorrect={false}
          />

          <Text style={styles.label}>Secret</Text>
          <TextInput
            style={styles.input}
            value={secret}
            onChangeText={setSecret}
            placeholder="device secret"
            placeholderTextColor={colors.placeholder}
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
            placeholderTextColor={colors.placeholder}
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

        <Text style={styles.sectionTitle}>Registered Devices</Text>

        {loading ? (
          <ActivityIndicator color={colors.primary} style={{ marginTop: 20 }} />
        ) : devices.length === 0 ? (
          <View style={styles.emptyCard}>
            <Text style={styles.emptyTitle}>No devices yet</Text>
            <Text style={styles.emptyText}>
              Pair your Raspberry Pi via Bluetooth or QR above.
            </Text>
          </View>
        ) : (
          devices.map((device) => {
            const info = faceStatusInfo(
              device.face_status,
              colors,
              device.face_label
            );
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
                      { backgroundColor: info.color + '20' },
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

const createStyles = (c: AppColors) =>
  StyleSheet.create({
    container: {
      flex: 1,
      backgroundColor: c.bg,
    },
    content: {
      padding: 20,
      paddingTop: 20,
      paddingBottom: 40,
    },
    title: {
      color: c.brand,
      fontSize: 28,
      fontWeight: '800',
      letterSpacing: -0.3,
    },
    subtitle: {
      color: c.muted,
      fontSize: 13,
      lineHeight: 20,
      marginTop: 6,
      marginBottom: 18,
    },
    infoCard: {
      backgroundColor: c.heroBg,
      borderWidth: 1,
      borderColor: c.heroBorder,
      borderRadius: 16,
      padding: 16,
      marginBottom: 18,
    },
    infoTitle: {
      color: c.heroText,
      fontSize: 15,
      fontWeight: '800',
      marginBottom: 6,
    },
    infoText: {
      color: c.heroSub,
      fontSize: 12,
      lineHeight: 19,
    },
    faceNoteCard: {
      backgroundColor: c.warningSoft,
      borderRadius: 16,
      padding: 16,
      marginBottom: 20,
    },
    faceCardHeader: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 7,
      marginBottom: 6,
    },
    faceNoteTitle: {
      color: c.warningText,
      fontSize: 15,
      fontWeight: '800',
    },
    faceNoteText: {
      color: c.warningSub,
      fontSize: 12,
      lineHeight: 19,
    },
    previewWaiting: {
      marginTop: 12,
      padding: 16,
      borderRadius: 12,
      backgroundColor: c.card,
      flexDirection: 'row',
      alignItems: 'center',
      gap: 10,
    },
    previewWaitingText: {
      flex: 1,
      color: c.muted,
      fontSize: 12,
    },
    dashboardButton: {
      backgroundColor: c.primary,
      borderRadius: 11,
      paddingVertical: 12,
      flexDirection: 'row',
      gap: 8,
      alignItems: 'center',
      justifyContent: 'center',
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
      color: c.warningText,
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
      color: c.text,
      fontSize: 14,
      fontWeight: '800',
    },
    progressTrack: {
      height: 8,
      borderRadius: 6,
      backgroundColor: c.card,
      overflow: 'hidden',
    },
    progressFill: {
      height: 8,
      borderRadius: 6,
      backgroundColor: c.primary,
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
      color: c.text,
      fontSize: 13,
      fontWeight: '700',
    },
    faceAvatar: {
      width: 40,
      height: 40,
      borderRadius: 13,
      backgroundColor: c.primarySoft,
      alignItems: 'center',
      justifyContent: 'center',
      marginRight: 12,
    },
    faceAvatarText: {
      color: c.primarySoftText,
      fontSize: 16,
      fontWeight: '800',
    },
    formCard: {
      backgroundColor: c.card,
      borderRadius: 18,
      padding: 18,
      borderWidth: 1,
      borderColor: c.border,
      marginBottom: 24,
    },
    formTitle: {
      fontSize: 17,
      fontWeight: '800',
      color: c.text,
      marginBottom: 16,
    },
    label: {
      fontSize: 13,
      fontWeight: '700',
      color: c.textSecondary,
      marginBottom: 6,
    },
    input: {
      backgroundColor: c.inputBg,
      borderWidth: 1,
      borderColor: c.inputBorder,
      borderRadius: 11,
      paddingHorizontal: 13,
      paddingVertical: 12,
      fontSize: 14,
      color: c.text,
      marginBottom: 14,
    },
    button: {
      backgroundColor: c.primaryDark,
      padding: 14,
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
      color: c.text,
      fontSize: 17,
      fontWeight: '800',
      marginBottom: 12,
    },
    emptyCard: {
      backgroundColor: c.card,
      padding: 24,
      borderRadius: 16,
      alignItems: 'center',
      borderWidth: 1,
      borderColor: c.border,
    },
    emptyTitle: {
      fontSize: 15,
      fontWeight: '800',
      color: c.text,
    },
    emptyText: {
      color: c.muted,
      fontSize: 12,
      marginTop: 6,
      textAlign: 'center',
    },
    deviceCard: {
      backgroundColor: c.card,
      borderRadius: 15,
      padding: 14,
      marginBottom: 10,
      flexDirection: 'row',
      alignItems: 'center',
      borderWidth: 1,
      borderColor: c.border,
    },
    deviceInfo: {
      flex: 1,
    },
    deviceName: {
      color: c.text,
      fontSize: 14,
      fontWeight: '800',
    },
    deviceId: {
      color: c.muted,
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
      color: c.danger,
      fontSize: 12,
      fontWeight: '700',
      marginLeft: 8,
    },
    scanButton: {
      backgroundColor: c.primary,
      padding: 13,
      borderRadius: 12,
      flexDirection: 'row',
      gap: 8,
      alignItems: 'center',
      justifyContent: 'center',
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
      color: c.muted,
      fontWeight: '700',
    },
  });

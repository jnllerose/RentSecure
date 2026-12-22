import { useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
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

import { api, type Device } from '@/lib/api';

const GUIDANCE = ['Look straight', 'Turn left', 'Turn right', 'Look up', 'Look down'];

function faceStatusInfo(status: string | null): { label: string; color: string } {
  switch (status) {
    case 'trained':
      return { label: 'Face trained', color: '#287252' };
    case 'in_progress':
      return { label: 'Training…', color: '#93681D' };
    case 'capturing':
      return { label: 'Capturing…', color: '#93681D' };
    case 'pending':
      return { label: 'Preview…', color: '#93681D' };
    case 'failed':
      return { label: 'Training failed', color: '#C24141' };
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
  const [phase, setPhase] = useState<'idle' | 'preview' | 'collecting'>('idle');
  const [guidance, setGuidance] = useState('');
  const lastPreviewAtRef = useRef<string | null>(null);

  const loadDevices = useCallback(async () => {
    try {
      setDevices(await api.getDevices());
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
      setPhase('collecting');
      setGuidance(GUIDANCE[0]);
    } catch (e) {
      Alert.alert(
        'Error',
        e instanceof Error ? e.message : 'Could not start collection.'
      );
    }
  }

  useEffect(() => {
    if (phase !== 'preview' && phase !== 'collecting') return;
    let active = true;

    async function pollPreview() {
      while (active) {
        try {
          const p = await api.getFacePreview(lastPreviewAtRef.current);
          if (!active) break;
          if (!p.unchanged && p.frame) {
            setPreview(p.frame);
            if (p.updated_at) lastPreviewAtRef.current = p.updated_at;
          }
        } catch {}
        await new Promise((resolve) => setTimeout(resolve, 80));
      }
    }

    void pollPreview();
    return () => {
      active = false;
    };
  }, [phase]);

  useEffect(() => {
    if (phase !== 'collecting') return;
    let i = 0;
    let active = true;
    const timer = setInterval(async () => {
      setGuidance(GUIDANCE[i % GUIDANCE.length]);
      i++;
      try {
        const list = await api.getDevices();
        const d = list[0];
        if (d && (d.face_status === 'trained' || d.face_status === 'failed')) {
          if (active) {
            setPhase('idle');
            setPreview(null);
            setGuidance('');
            await loadDevices();
          }
        }
      } catch {}
    }, 1500);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [phase, loadDevices]);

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

        <View style={styles.faceNoteCard}>
          <Text style={styles.faceNoteTitle}>Register your face</Text>
          <Text style={styles.faceNoteText}>
            {phase === 'idle'
              ? 'Tap "Register face" for a live preview, then "Start collecting" to capture.'
              : phase === 'preview'
                ? 'Position your face in the preview, then tap "Start collecting".'
                : 'Follow the guidance: look straight, left, right, up, and down.'}
          </Text>
          {preview != null && phase !== 'idle' && (
            <Image
              source={{ uri: `data:image/jpeg;base64,${preview}` }}
              style={styles.preview}
              fadeDuration={0}
            />
          )}
          {phase === 'collecting' && (
            <Text style={styles.guidance}>{guidance}</Text>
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
        </View>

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
            const info = faceStatusInfo(device.face_status);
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
    fontSize: 16,
    fontWeight: '800',
    textAlign: 'center',
    marginTop: 12,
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

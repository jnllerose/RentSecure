import { router, useFocusEffect, type Href } from 'expo-router';
import { useCallback, useState } from 'react';
import {
  Alert,
  Pressable,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  View,
} from 'react-native';
import { api, type AppSettings, type DeviceStatus } from '@/lib/api';
import { useAuth } from '@/lib/auth-context';

type SettingToggleProps = {
  title: string;
  description: string;
  value: boolean;
  onValueChange: (value: boolean) => void;
};

function SettingToggle({
  title,
  description,
  value,
  onValueChange,
}: SettingToggleProps) {
  return (
    <View style={styles.settingRow}>
      <View style={styles.settingText}>
        <Text style={styles.settingTitle}>{title}</Text>
        <Text style={styles.description}>{description}</Text>
      </View>
      <Switch
        value={value}
        onValueChange={onValueChange}
        trackColor={{ false: '#D4DDD7', true: '#8CC7A9' }}
        thumbColor={value ? '#287252' : '#FFFFFF'}
      />
    </View>
  );
}

export default function SettingsScreen() {
  const { signOut } = useAuth();
  const [intrusionAlerts, setIntrusionAlerts] = useState(true);
  const [voiceSOSAlerts, setVoiceSOSAlerts] = useState(true);
  const [deviceSounds, setDeviceSounds] = useState(true);
  const [snapshotAlerts, setSnapshotAlerts] = useState(true);
  const [acknowledgmentSeconds, setAcknowledgmentSeconds] = useState(30);
  const [deviceStatus, setDeviceStatus] = useState<DeviceStatus | null>(null);

  useFocusEffect(
    useCallback(() => {
      let active = true;

      Promise.all([api.getSettings(), api.getDeviceStatus()])
        .then(([settings, status]) => {
          if (!active) return;
          setIntrusionAlerts(settings.intrusion_alerts);
          setVoiceSOSAlerts(settings.voice_sos_alerts);
          setDeviceSounds(settings.device_sounds);
          setSnapshotAlerts(settings.snapshot_alerts);
          setAcknowledgmentSeconds(settings.acknowledgment_seconds);
          setDeviceStatus(status);
        })
        .catch((error: unknown) => {
          console.error('Failed to load settings:', error);
          if (!active) return;
          Alert.alert(
            'Unable to load settings',
            error instanceof Error ? error.message : 'Please try again.'
          );
        });

      return () => {
        active = false;
      };
    }, [])
  );

  const updateToggle = async (
    key: keyof Pick<
      AppSettings,
      'intrusion_alerts' | 'voice_sos_alerts' | 'device_sounds' | 'snapshot_alerts'
    >,
    value: boolean,
    setter: (value: boolean) => void
  ) => {
    try {
      await api.updateSettings({ [key]: value });
      setter(value);
    } catch (error) {
      console.error('Failed to save setting:', error);
      Alert.alert(
        'Error',
        error instanceof Error ? error.message : 'Unable to save this setting.'
      );
    }
  };

  const changeAcknowledgment = async (seconds: number) => {
    try {
      await api.updateSettings({ acknowledgment_seconds: seconds });
      setAcknowledgmentSeconds(seconds);
    } catch (error) {
      console.error('Failed to save acknowledgment timeout:', error);
      Alert.alert(
        'Error',
        error instanceof Error ? error.message : 'Unable to save this setting.'
      );
    }
  };

  const showDevices = () => {
    router.push('/devices');
  };

  const showDeviceInfo = () => {
    Alert.alert(
      'Device Information',
      'Device: RentSecure\n' +
        'Hardware: Raspberry Pi 4B\n' +
        `Connection: ${deviceStatus?.status ?? 'Unknown'}\n\n` +
        'Device details are shared through the RentSecure backend.'
    );
  };

  const showResetConfirmation = () => {
    Alert.alert(
      'Reset Settings',
      'Reset all settings saved by this screen?',
      [
        { text: 'Cancel', style: 'cancel' },
        {
          text: 'Reset',
          style: 'destructive',
          onPress: async () => {
            try {
              await api.updateSettings({
                intrusion_alerts: true,
                voice_sos_alerts: true,
                device_sounds: true,
                snapshot_alerts: true,
                acknowledgment_seconds: 30,
              });
              setIntrusionAlerts(true);
              setVoiceSOSAlerts(true);
              setDeviceSounds(true);
              setSnapshotAlerts(true);
              setAcknowledgmentSeconds(30);
              Alert.alert('Reset Complete', 'Settings have been reset.');
            } catch (error) {
              console.error('Failed to reset settings:', error);
              Alert.alert(
                'Error',
                error instanceof Error
                  ? error.message
                  : 'Could not reset the settings.'
              );
            }
          },
        },
      ]
    );
  };

  return (
    <ScrollView
      style={styles.container}
      contentContainerStyle={styles.content}
    >

      <Text style={styles.heading}>Device Settings</Text>
      <Text style={styles.subtitle}>
        Configure your RentSecure preferences
      </Text>

      {/* Device Status */}
      <View style={styles.statusCard}>
        <View style={styles.statusIcon}>
          <Text style={styles.statusEmoji}>⌁</Text>
        </View>

        <View style={styles.statusInfo}>
          <Text style={styles.cardTitle}>RentSecure Device</Text>
          <Text
            style={[
              styles.statusUnknown,
              deviceStatus?.status === 'Online' && { color: '#176548' },
            ]}
          >
            Connection: {deviceStatus?.status ?? 'Unknown'}
          </Text>
          <Text style={styles.description}>
            {deviceStatus?.status === 'Online'
              ? `Mode: ${deviceStatus.mode ?? 'Home'} · Door: ${
                  deviceStatus.door_open === true
                    ? 'Open'
                    : deviceStatus.door_open === false
                      ? 'Closed'
                      : 'Unknown'
                }`
              : 'Use Bluetooth Control below to pair or configure Wi-Fi.'}
          </Text>
        </View>
      </View>

      {/* Alert Preferences */}
      <Text style={styles.sectionTitle}>ALERT PREFERENCES</Text>

      <View style={styles.card}>
        <SettingToggle
          title="Intrusion Alerts"
          description="Door and window intrusion alert preference."
          value={intrusionAlerts}
          onValueChange={(value) =>
            updateToggle('intrusion_alerts', value, setIntrusionAlerts)
          }
        />

        <View style={styles.separator} />

        <SettingToggle
          title="Voice SOS Alerts"
          description="Voice SOS alert preference."
          value={voiceSOSAlerts}
          onValueChange={(value) =>
            updateToggle('voice_sos_alerts', value, setVoiceSOSAlerts)
          }
        />

        <View style={styles.separator} />

        <SettingToggle
          title="Event Snapshot Alerts"
          description="Camera event snapshot notification preference."
          value={snapshotAlerts}
          onValueChange={(value) =>
            updateToggle('snapshot_alerts', value, setSnapshotAlerts)
          }
        />

        <View style={styles.separator} />

        <SettingToggle
          title="Device Sound"
          description="Buzzer preference for the security device."
          value={deviceSounds}
          onValueChange={(value) =>
            updateToggle('device_sounds', value, setDeviceSounds)
          }
        />
      </View>

      {/* Emergency Escalation */}
      <Text style={styles.sectionTitle}>EMERGENCY ESCALATION</Text>

      <View style={styles.card}>
        <Text style={styles.settingTitle}>
          Acknowledgment Timeout
        </Text>

        <Text style={styles.description}>
          Time allowed for the primary contact to acknowledge an
          intrusion SMS.
        </Text>

        <View style={styles.timeoutRow}>
          {[15, 30, 45, 60].map((seconds) => (
            <Pressable
              key={seconds}
              style={({ pressed }) => [
                styles.timeoutButton,
                acknowledgmentSeconds === seconds &&
                  styles.timeoutButtonActive,
                pressed && { opacity: 0.7 },
              ]}
              onPress={() => changeAcknowledgment(seconds)}
              accessibilityRole="button"
              accessibilityState={{
                selected: acknowledgmentSeconds === seconds,
              }}
            >
              <Text
                style={[
                  styles.timeoutText,
                  acknowledgmentSeconds === seconds &&
                    styles.timeoutTextActive,
                ]}
              >
                {seconds}s
              </Text>
            </Pressable>
          ))}
        </View>

        <Text style={styles.note}>
          Default: 30 seconds. Synced automatically to the Raspberry Pi every 15 seconds.
        </Text>
      </View>

      {/* Device Information */}
      <Text style={styles.sectionTitle}>DEVICE INFORMATION</Text>

      <Pressable
        style={({ pressed }) => [
          styles.actionCard,
          pressed && styles.pressedCard,
        ]}
        onPress={showDevices}
        accessibilityRole="button"
      >
        <View style={styles.actionIcon}>
          <Text style={styles.actionEmoji}>⎔</Text>
        </View>

        <View style={styles.actionText}>
          <Text style={styles.settingTitle}>Devices</Text>
          <Text style={styles.description}>
            Register, pair (QR), and manage your device.
          </Text>
        </View>

        <Text style={styles.chevron}>›</Text>
      </Pressable>

      <Pressable
        style={({ pressed }) => [
          styles.actionCard,
          pressed && styles.pressedCard,
        ]}
        onPress={() => router.push('/device-ble' as Href)}
        accessibilityRole="button"
      >
        <View style={styles.actionIcon}>
          <Text style={styles.actionEmoji}>ᛒ</Text>
        </View>

        <View style={styles.actionText}>
          <Text style={styles.settingTitle}>Bluetooth Control &amp; Wi-Fi Setup</Text>
          <Text style={styles.description}>
            Pair via Bluetooth, set Wi-Fi, toggle offline mode, or transfer ownership.
          </Text>
        </View>

        <Text style={styles.chevron}>›</Text>
      </Pressable>

      <Pressable
        style={({ pressed }) => [
          styles.actionCard,
          pressed && styles.pressedCard,
        ]}
        onPress={showDeviceInfo}
        accessibilityRole="button"
      >
        <View style={styles.actionIcon}>
          <Text style={styles.actionEmoji}>ⓘ</Text>
        </View>

        <View style={styles.actionText}>
          <Text style={styles.settingTitle}>Hardware Information</Text>
          <Text style={styles.description}>
            View the device model and connection status.
          </Text>
        </View>

        <Text style={styles.chevron}>›</Text>
      </Pressable>

      {/* Maintenance */}
      <Text style={styles.sectionTitle}>MAINTENANCE</Text>

      <Pressable
        style={({ pressed }) => [
          styles.resetButton,
          pressed && { opacity: 0.7 },
        ]}
        onPress={showResetConfirmation}
        accessibilityRole="button"
      >
        <Text style={styles.resetText}>Reset Settings</Text>
      </Pressable>

      <Pressable
        style={({ pressed }) => [
          styles.signOutButton,
          pressed && { opacity: 0.7 },
        ]}
        onPress={() => signOut()}
        accessibilityRole="button"
      >
        <Text style={styles.signOutText}>Sign Out</Text>
      </Pressable>

      <Text style={styles.footer}>
        RentSecure • Portable renter security
      </Text>

      <Text style={styles.disclaimer}>
        Preferences are stored in the shared database for the backend and
        security device.
      </Text>
    </ScrollView>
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
    paddingBottom: 36,
  },
  backButton: {
    alignSelf: 'flex-start',
    paddingVertical: 8,
    marginBottom: 12,
  },
  backText: {
    color: '#287252',
    fontSize: 15,
    fontWeight: '700',
  },
  heading: {
    color: '#153C32',
    fontSize: 30,
    fontWeight: '800',
  },
  subtitle: {
    color: '#64736D',
    fontSize: 14,
    marginTop: 5,
    marginBottom: 24,
  },
  statusCard: {
    backgroundColor: '#FFFFFF',
    borderColor: '#E5EBE7',
    borderWidth: 1,
    borderRadius: 20,
    padding: 18,
    flexDirection: 'row',
    alignItems: 'center',
    marginBottom: 28,
  },
  statusIcon: {
    width: 48,
    height: 48,
    borderRadius: 15,
    backgroundColor: '#DDEFE6',
    alignItems: 'center',
    justifyContent: 'center',
    marginRight: 14,
  },
  statusEmoji: {
    color: '#287252',
    fontSize: 29,
  },
  statusInfo: {
    flex: 1,
  },
  cardTitle: {
    color: '#24372F',
    fontSize: 16,
    fontWeight: '700',
    marginBottom: 5,
  },
  statusUnknown: {
    color: '#93681D',
    fontSize: 12,
    fontWeight: '700',
    marginBottom: 4,
  },
  sectionTitle: {
    color: '#78877F',
    fontSize: 11,
    fontWeight: '800',
    letterSpacing: 1.2,
    marginBottom: 12,
  },
  card: {
    backgroundColor: '#FFFFFF',
    borderRadius: 18,
    paddingHorizontal: 16,
    paddingVertical: 4,
    marginBottom: 28,
    borderWidth: 1,
    borderColor: '#E5EBE7',
  },
  settingRow: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 16,
  },
  settingText: {
    flex: 1,
    paddingRight: 12,
  },
  settingTitle: {
    color: '#24372F',
    fontSize: 14,
    fontWeight: '700',
    marginBottom: 5,
  },
  description: {
    color: '#78877F',
    fontSize: 12,
    lineHeight: 18,
  },
  separator: {
    height: 1,
    backgroundColor: '#E9EEEB',
  },
  timeoutRow: {
    flexDirection: 'row',
    gap: 8,
    marginTop: 18,
    marginBottom: 14,
  },
  timeoutButton: {
    flex: 1,
    paddingVertical: 12,
    borderRadius: 10,
    borderWidth: 1,
    borderColor: '#D8E2DC',
    alignItems: 'center',
    backgroundColor: '#F5F7F6',
  },
  timeoutButtonActive: {
    backgroundColor: '#287252',
    borderColor: '#287252',
  },
  timeoutText: {
    color: '#245B45',
    fontWeight: '700',
  },
  timeoutTextActive: {
    color: '#FFFFFF',
  },
  note: {
    color: '#78877F',
    fontSize: 11,
    lineHeight: 17,
    marginBottom: 12,
  },
  actionCard: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#FFFFFF',
    borderRadius: 16,
    borderWidth: 1,
    borderColor: '#E5EBE7',
    padding: 16,
    marginBottom: 28,
  },
  pressedCard: {
    opacity: 0.7,
    backgroundColor: '#EAF0EC',
  },
  actionIcon: {
    width: 42,
    height: 42,
    borderRadius: 12,
    backgroundColor: '#DDEFE6',
    alignItems: 'center',
    justifyContent: 'center',
    marginRight: 12,
  },
  actionEmoji: {
    color: '#287252',
    fontSize: 24,
  },
  actionText: {
    flex: 1,
    paddingRight: 8,
  },
  chevron: {
    color: '#287252',
    fontSize: 28,
  },
  resetButton: {
    borderColor: '#DCA6A6',
    borderWidth: 1,
    borderRadius: 12,
    padding: 15,
    alignItems: 'center',
    backgroundColor: '#FFF5F4',
    marginBottom: 20,
  },
  resetText: {
    color: '#A33F3F',
    fontSize: 14,
    fontWeight: '800',
  },
  signOutButton: {
    backgroundColor: '#203F35',
    borderRadius: 12,
    padding: 15,
    alignItems: 'center',
    marginBottom: 20,
  },
  signOutText: {
    color: '#FFFFFF',
    fontSize: 14,
    fontWeight: '800',
  },
  footer: {
    textAlign: 'center',
    color: '#78877F',
    fontSize: 11,
    marginTop: 8,
  },
  disclaimer: {
    textAlign: 'center',
    color: '#93A098',
    fontSize: 11,
    lineHeight: 17,
    marginTop: 8,
  },
});

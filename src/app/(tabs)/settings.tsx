import { Ionicons } from '@expo/vector-icons';
import { router, useFocusEffect, type Href } from 'expo-router';
import { useCallback, useMemo, useState } from 'react';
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
import {
  useAppTheme,
  type AppColors,
  type ThemePreference,
} from '@/lib/theme-context';

type SettingToggleProps = {
  title: string;
  description: string;
  value: boolean;
  onValueChange: (value: boolean) => void;
  colors: AppColors;
};

function SettingToggle({
  title,
  description,
  value,
  onValueChange,
  colors,
}: SettingToggleProps) {
  return (
    <View style={toggleStyles.row}>
      <View style={toggleStyles.text}>
        <Text style={[toggleStyles.title, { color: colors.text }]}>{title}</Text>
        <Text style={[toggleStyles.desc, { color: colors.muted }]}>
          {description}
        </Text>
      </View>
      <Switch
        value={value}
        onValueChange={onValueChange}
        trackColor={{
          false: colors.switchTrackOff,
          true: colors.switchTrackOn,
        }}
        thumbColor={value ? colors.primary : '#FFFFFF'}
      />
    </View>
  );
}

const toggleStyles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 15,
  },
  text: {
    flex: 1,
    paddingRight: 12,
  },
  title: {
    fontSize: 14,
    fontWeight: '700',
    marginBottom: 4,
  },
  desc: {
    fontSize: 12,
    lineHeight: 18,
  },
});

const THEME_OPTIONS: {
  key: ThemePreference;
  label: string;
  icon: keyof typeof Ionicons.glyphMap;
}[] = [
  { key: 'light', label: 'Light', icon: 'sunny-outline' },
  { key: 'dark', label: 'Dark', icon: 'moon-outline' },
  { key: 'system', label: 'System', icon: 'phone-portrait-outline' },
];

export default function SettingsScreen() {
  const { signOut } = useAuth();
  const { colors, preference, setPreference } = useAppTheme();
  const styles = useMemo(() => createStyles(colors), [colors]);

  const [intrusionAlerts, setIntrusionAlerts] = useState(true);
  const [voiceSOSAlerts, setVoiceSOSAlerts] = useState(true);
  const [deviceSounds, setDeviceSounds] = useState(true);
  const [snapshotAlerts, setSnapshotAlerts] = useState(true);
  const [acknowledgmentSeconds, setAcknowledgmentSeconds] = useState(30);
  const [deviceStatus, setDeviceStatus] = useState<DeviceStatus | null>(null);
  const [silencing, setSilencing] = useState(false);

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
      | 'intrusion_alerts'
      | 'voice_sos_alerts'
      | 'device_sounds'
      | 'snapshot_alerts'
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

  const silenceBuzzerNow = async () => {
    if (silencing) return;
    setSilencing(true);
    try {
      const updated = await api.silenceAlarm();
      setDeviceStatus(updated);
      Alert.alert(
        'Buzzer Silenced',
        'Silence command sent — the Pi siren will stop within 2 seconds.'
      );
    } catch (error) {
      Alert.alert(
        'Unable to silence buzzer',
        error instanceof Error
          ? error.message
          : 'Try Bluetooth Control if the device is offline.'
      );
    } finally {
      setSilencing(false);
    }
  };

  const showDeviceInfo = () => {
    Alert.alert(
      'Hardware Information',
      'Device: RentSecure Edge Security Unit\n' +
        'Board: Raspberry Pi 4B (2 GB)\n' +
        'Sensors: Reed Switch · AMG8833 Thermal · OV5647 IR Camera · INMP441 Mic\n' +
        'Cellular: SIMCom A7670C 4G LTE GSM\n' +
        `Connection: ${deviceStatus?.status ?? 'Unknown'}\n` +
        `Firmware: ${deviceStatus?.firmware ? `v${deviceStatus.firmware}` : 'Unknown'}`
    );
  };

  const showResetConfirmation = () => {
    Alert.alert(
      'Reset Settings',
      'Reset all alert preferences to their defaults?',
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

  const isOnline = deviceStatus?.status === 'Online';

  return (
    <ScrollView
      style={styles.container}
      contentContainerStyle={styles.content}
      showsVerticalScrollIndicator={false}
    >
      <Text style={styles.heading}>Settings</Text>
      <Text style={styles.subtitle}>
        Configure alerts, appearance &amp; device controls.
      </Text>

      {/* Device Status Summary */}
      <View style={styles.statusCard}>
        <View style={styles.statusIcon}>
          <Ionicons
            name="hardware-chip-outline"
            size={24}
            color={colors.primary}
          />
        </View>

        <View style={styles.statusInfo}>
          <Text style={styles.cardTitle}>RentSecure Device</Text>
          <Text
            style={[
              styles.statusText,
              { color: isOnline ? colors.primary : colors.warningText },
            ]}
          >
            Connection: {deviceStatus?.status ?? 'Unknown'}
          </Text>
          <Text style={styles.description}>
            {isOnline
              ? `Mode: ${deviceStatus?.mode ?? 'Home'} · Door: ${
                  deviceStatus?.door_open === true
                    ? 'Open'
                    : deviceStatus?.door_open === false
                      ? 'Closed'
                      : 'Unknown'
                }`
              : 'Use Bluetooth Control below to pair or configure Wi-Fi.'}
          </Text>
        </View>
      </View>

      {/* Appearance (Light / Dark / System) */}
      <Text style={styles.sectionTitle}>APPEARANCE</Text>

      <View style={styles.cardPadded}>
        <Text style={styles.settingTitle}>App Theme</Text>
        <Text style={styles.description}>
          Switch between Light, Dark, or follow your phone&apos;s system theme.
        </Text>

        <View style={styles.segmentRow}>
          {THEME_OPTIONS.map((opt) => {
            const active = preference === opt.key;
            return (
              <Pressable
                key={opt.key}
                style={({ pressed }) => [
                  styles.segmentBtn,
                  active && styles.segmentBtnActive,
                  pressed && { opacity: 0.78 },
                ]}
                onPress={() => setPreference(opt.key)}
                accessibilityRole="button"
                accessibilityState={{ selected: active }}
              >
                <Ionicons
                  name={opt.icon}
                  size={16}
                  color={active ? '#FFFFFF' : colors.textSecondary}
                />
                <Text
                  style={[
                    styles.segmentText,
                    active && styles.segmentTextActive,
                  ]}
                >
                  {opt.label}
                </Text>
              </Pressable>
            );
          })}
        </View>
      </View>

      {/* Alert Preferences */}
      <Text style={styles.sectionTitle}>ALERT PREFERENCES</Text>

      <View style={styles.card}>
        <SettingToggle
          title="Intrusion Alerts"
          description="Door and window intrusion push & event alerts."
          value={intrusionAlerts}
          onValueChange={(value) =>
            updateToggle('intrusion_alerts', value, setIntrusionAlerts)
          }
          colors={colors}
        />

        <View style={styles.separator} />

        <SettingToggle
          title="Voice SOS Alerts"
          description="Trigger emergency alert on spoken distress keywords."
          value={voiceSOSAlerts}
          onValueChange={(value) =>
            updateToggle('voice_sos_alerts', value, setVoiceSOSAlerts)
          }
          colors={colors}
        />

        <View style={styles.separator} />

        <SettingToggle
          title="Event Snapshot Alerts"
          description="Attach camera snapshot & clip notifications."
          value={snapshotAlerts}
          onValueChange={(value) =>
            updateToggle('snapshot_alerts', value, setSnapshotAlerts)
          }
          colors={colors}
        />

        <View style={styles.separator} />

        <SettingToggle
          title="Device Sound"
          description="Enable or mute the hardware buzzer on the Pi."
          value={deviceSounds}
          onValueChange={(value) =>
            updateToggle('device_sounds', value, setDeviceSounds)
          }
          colors={colors}
        />
      </View>

      {/* Emergency Escalation */}
      <Text style={styles.sectionTitle}>EMERGENCY ESCALATION</Text>

      <View style={styles.cardPadded}>
        <Text style={styles.settingTitle}>Acknowledgment Timeout</Text>
        <Text style={styles.description}>
          Time allowed to tap &ldquo;I&apos;m safe&rdquo; before secondary
          contacts receive an SMS escalation.
        </Text>

        <View style={styles.timeoutRow}>
          {[15, 30, 45, 60].map((seconds) => (
            <Pressable
              key={seconds}
              style={({ pressed }) => [
                styles.timeoutButton,
                acknowledgmentSeconds === seconds && styles.timeoutButtonActive,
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
                  acknowledgmentSeconds === seconds && styles.timeoutTextActive,
                ]}
              >
                {seconds}s
              </Text>
            </Pressable>
          ))}
        </View>

        <Text style={styles.note}>
          Default: 30 seconds. Synced automatically to the Raspberry Pi every 15
          seconds.
        </Text>
      </View>

      {/* Device Controls */}
      <Text style={styles.sectionTitle}>DEVICE CONTROLS</Text>

      <View style={styles.actionGroup}>
        <Pressable
          style={({ pressed }) => [
            styles.actionCard,
            pressed && styles.pressedCard,
          ]}
          onPress={() => router.push('/devices')}
          accessibilityRole="button"
        >
          <View style={styles.actionIcon}>
            <Ionicons name="scan-outline" size={20} color={colors.primary} />
          </View>
          <View style={styles.actionText}>
            <Text style={styles.settingTitle}>Devices &amp; Face Enrollment</Text>
            <Text style={styles.description}>
              Register faces with live preview, manage paired Pi &amp; QR setup.
            </Text>
          </View>
          <Ionicons name="chevron-forward" size={20} color={colors.muted} />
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
            <Ionicons name="bluetooth" size={20} color={colors.primary} />
          </View>
          <View style={styles.actionText}>
            <Text style={styles.settingTitle}>
              Bluetooth Control &amp; Wi-Fi Setup
            </Text>
            <Text style={styles.description}>
              Pair via Bluetooth, set Wi-Fi, toggle offline mode, or transfer
              ownership.
            </Text>
          </View>
          <Ionicons name="chevron-forward" size={20} color={colors.muted} />
        </Pressable>

        <Pressable
          style={({ pressed }) => [
            styles.actionCard,
            pressed && styles.pressedCard,
            silencing && { opacity: 0.6 },
          ]}
          onPress={() => void silenceBuzzerNow()}
          disabled={silencing}
          accessibilityRole="button"
        >
          <View
            style={[styles.actionIcon, { backgroundColor: colors.dangerSoft }]}
          >
            <Ionicons
              name="volume-mute-outline"
              size={20}
              color={colors.danger}
            />
          </View>
          <View style={styles.actionText}>
            <Text style={styles.settingTitle}>
              {silencing ? 'Silencing Buzzer…' : 'Silence Active Buzzer'}
            </Text>
            <Text style={styles.description}>
              Manually stop the Pi siren remotely if an alarm is sounding.
            </Text>
          </View>
          <Ionicons name="chevron-forward" size={20} color={colors.muted} />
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
            <Ionicons
              name="information-circle-outline"
              size={21}
              color={colors.primary}
            />
          </View>
          <View style={styles.actionText}>
            <Text style={styles.settingTitle}>Hardware Information</Text>
            <Text style={styles.description}>
              View board model, sensors, and firmware details.
            </Text>
          </View>
          <Ionicons name="chevron-forward" size={20} color={colors.muted} />
        </Pressable>
      </View>

      {/* Maintenance */}
      <Text style={styles.sectionTitle}>ACCOUNT &amp; MAINTENANCE</Text>

      <Pressable
        style={({ pressed }) => [
          styles.resetButton,
          pressed && { opacity: 0.75 },
        ]}
        onPress={showResetConfirmation}
        accessibilityRole="button"
      >
        <Text style={styles.resetText}>Reset Alert Settings</Text>
      </Pressable>

      <Pressable
        style={({ pressed }) => [
          styles.signOutButton,
          pressed && { opacity: 0.75 },
        ]}
        onPress={() => signOut()}
        accessibilityRole="button"
      >
        <Ionicons name="log-out-outline" size={18} color="#FFFFFF" />
        <Text style={styles.signOutText}>Sign Out</Text>
      </Pressable>

      <Text style={styles.footer}>RentSecure • Portable renter security</Text>
      <Text style={styles.disclaimer}>
        Preferences are synced securely with the RentSecure backend and your
        device.
      </Text>
    </ScrollView>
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
      paddingTop: 56,
      paddingBottom: 36,
    },
    heading: {
      color: c.brand,
      fontSize: 30,
      fontWeight: '800',
      letterSpacing: -0.4,
    },
    subtitle: {
      color: c.muted,
      fontSize: 13,
      marginTop: 5,
      marginBottom: 22,
    },
    statusCard: {
      backgroundColor: c.card,
      borderColor: c.border,
      borderWidth: 1,
      borderRadius: 20,
      padding: 16,
      flexDirection: 'row',
      alignItems: 'center',
      marginBottom: 24,
    },
    statusIcon: {
      width: 48,
      height: 48,
      borderRadius: 15,
      backgroundColor: c.primarySoft,
      alignItems: 'center',
      justifyContent: 'center',
      marginRight: 14,
    },
    statusInfo: {
      flex: 1,
    },
    cardTitle: {
      color: c.text,
      fontSize: 16,
      fontWeight: '700',
      marginBottom: 3,
    },
    statusText: {
      fontSize: 12,
      fontWeight: '800',
      marginBottom: 3,
    },
    sectionTitle: {
      color: c.muted,
      fontSize: 11,
      fontWeight: '800',
      letterSpacing: 1.2,
      marginBottom: 11,
    },
    card: {
      backgroundColor: c.card,
      borderRadius: 18,
      paddingHorizontal: 16,
      paddingVertical: 4,
      marginBottom: 24,
      borderWidth: 1,
      borderColor: c.border,
    },
    cardPadded: {
      backgroundColor: c.card,
      borderRadius: 18,
      padding: 16,
      marginBottom: 24,
      borderWidth: 1,
      borderColor: c.border,
    },
    settingTitle: {
      color: c.text,
      fontSize: 14,
      fontWeight: '700',
      marginBottom: 4,
    },
    description: {
      color: c.muted,
      fontSize: 12,
      lineHeight: 18,
    },
    separator: {
      height: 1,
      backgroundColor: c.divider,
    },
    segmentRow: {
      flexDirection: 'row',
      gap: 8,
      marginTop: 14,
    },
    segmentBtn: {
      flex: 1,
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'center',
      gap: 6,
      paddingVertical: 11,
      borderRadius: 11,
      backgroundColor: c.cardAlt,
      borderWidth: 1,
      borderColor: c.border,
    },
    segmentBtnActive: {
      backgroundColor: c.primary,
      borderColor: c.primary,
    },
    segmentText: {
      color: c.textSecondary,
      fontSize: 12,
      fontWeight: '800',
    },
    segmentTextActive: {
      color: '#FFFFFF',
    },
    timeoutRow: {
      flexDirection: 'row',
      gap: 8,
      marginTop: 14,
      marginBottom: 12,
    },
    timeoutButton: {
      flex: 1,
      paddingVertical: 11,
      borderRadius: 10,
      borderWidth: 1,
      borderColor: c.border,
      alignItems: 'center',
      backgroundColor: c.cardAlt,
    },
    timeoutButtonActive: {
      backgroundColor: c.primary,
      borderColor: c.primary,
    },
    timeoutText: {
      color: c.textSecondary,
      fontWeight: '700',
      fontSize: 13,
    },
    timeoutTextActive: {
      color: '#FFFFFF',
    },
    note: {
      color: c.muted,
      fontSize: 11,
      lineHeight: 16,
    },
    actionGroup: {
      gap: 11,
      marginBottom: 24,
    },
    actionCard: {
      flexDirection: 'row',
      alignItems: 'center',
      backgroundColor: c.card,
      borderRadius: 16,
      borderWidth: 1,
      borderColor: c.border,
      padding: 15,
    },
    pressedCard: {
      opacity: 0.78,
      backgroundColor: c.pressed,
    },
    actionIcon: {
      width: 42,
      height: 42,
      borderRadius: 12,
      backgroundColor: c.primarySoft,
      alignItems: 'center',
      justifyContent: 'center',
      marginRight: 12,
    },
    actionText: {
      flex: 1,
      paddingRight: 8,
    },
    resetButton: {
      borderColor: c.dangerBorder,
      borderWidth: 1,
      borderRadius: 13,
      padding: 14,
      alignItems: 'center',
      backgroundColor: c.dangerSoft,
      marginBottom: 12,
    },
    resetText: {
      color: c.danger,
      fontSize: 14,
      fontWeight: '800',
    },
    signOutButton: {
      backgroundColor: c.primaryDark,
      borderRadius: 13,
      padding: 15,
      flexDirection: 'row',
      gap: 8,
      alignItems: 'center',
      justifyContent: 'center',
      marginBottom: 18,
    },
    signOutText: {
      color: '#FFFFFF',
      fontSize: 14,
      fontWeight: '800',
    },
    footer: {
      textAlign: 'center',
      color: c.muted,
      fontSize: 11,
      marginTop: 6,
    },
    disclaimer: {
      textAlign: 'center',
      color: c.muted,
      fontSize: 11,
      lineHeight: 16,
      marginTop: 6,
      opacity: 0.85,
    },
  });

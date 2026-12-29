
import { router, useFocusEffect, type Href } from 'expo-router';
import { useCallback, useState } from 'react';
import {
  Alert,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { api, type DeviceStatus, type SecurityMode } from '@/lib/api';

export default function HomeScreen() {
  const [selectedMode, setSelectedMode] = useState<SecurityMode>(null);
  const [deviceStatus, setDeviceStatus] = useState<DeviceStatus | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [silencing, setSilencing] = useState(false);

  const loadDashboard = useCallback(async () => {
    try {
      const [mode, status] = await Promise.all([
        api.getMode(),
        api.getDeviceStatus(),
      ]);
      setSelectedMode(mode.mode);
      setDeviceStatus(status);
      setApiError(null);
    } catch (error) {
      console.error('Failed to load dashboard:', error);
      setApiError(
        error instanceof Error ? error.message : 'Unable to reach the server.'
      );
    }
  }, []);

  useFocusEffect(
    useCallback(() => {
      void loadDashboard();
      const timer = setInterval(() => {
        void loadDashboard();
      }, 3000);
      return () => clearInterval(timer);
    }, [loadDashboard])
  );

  async function onRefresh() {
    setRefreshing(true);
    try {
      await loadDashboard();
    } finally {
      setRefreshing(false);
    }
  }

  async function selectMode(mode: Exclude<SecurityMode, null>) {
    try {
      const result = await api.updateMode(mode);
      setSelectedMode(result.mode);
      setApiError(null);
    } catch (error) {
      console.error('Failed to update security mode:', error);
      Alert.alert(
        'Unable to update mode',
        error instanceof Error ? error.message : 'Please try again.'
      );
    }
  }

  async function onSilenceAlarm() {
    if (silencing) return;
    setSilencing(true);
    try {
      const updated = await api.silenceAlarm();
      setDeviceStatus(updated);
      setApiError(null);
      Alert.alert(
        'Buzzer Silenced',
        'Silence command sent — the Pi buzzer will stop within 2 seconds.'
      );
    } catch (error) {
      Alert.alert(
        'Unable to silence buzzer',
        error instanceof Error ? error.message : 'Please try again or use Bluetooth Control.'
      );
    } finally {
      setSilencing(false);
    }
  }

  const isOnline = deviceStatus?.status === 'Online';
  const alarmActive = deviceStatus?.alarm_active === true;
  const doorOpen = deviceStatus?.door_open;
  const doorBadge =
    doorOpen === true
      ? { label: 'Open', color: '#B45335', bg: '#FCE9E3', dot: '#D9534F' }
      : doorOpen === false
        ? { label: 'Closed', color: '#176548', bg: '#DDEFE6', dot: '#287252' }
        : { label: 'Unknown', color: '#93681D', bg: '#FFF3D8', dot: '#D6A13D' };

  return (
    <ScrollView
      style={styles.container}
      contentContainerStyle={styles.content}
      refreshControl={
        <RefreshControl refreshing={refreshing} onRefresh={() => void onRefresh()} />
      }
    >
      {/* Header */}
      <View style={styles.header}>
        <View>
          <Text style={styles.brand}>RentSecure</Text>
          <Text style={styles.subtitle}>Your room, protected.</Text>
        </View>
      </View>

      {/* Active Alarm Banner */}
      {alarmActive && (
        <View style={styles.alarmBanner}>
          <Text style={styles.alarmBannerTitle}>ALARM SOUNDING</Text>
          <Text style={styles.alarmBannerText}>
            The security siren is currently active on your RentSecure Pi.
          </Text>
          <Pressable
            style={[styles.silencePrimaryBtn, silencing && { opacity: 0.65 }]}
            onPress={() => void onSilenceAlarm()}
            disabled={silencing}
          >
            <Text style={styles.silencePrimaryText}>
              {silencing ? 'Silencing…' : 'Silence Buzzer Now'}
            </Text>
          </Pressable>
        </View>
      )}

      {/* Device Status */}
      <View style={styles.statusCard}>
        <Text style={styles.sectionLabel}>DEVICE STATUS</Text>

        <View style={styles.statusRow}>
          <View
            style={[
              styles.statusDot,
              { backgroundColor: isOnline ? '#287252' : '#D6A13D' },
            ]}
          />

          <View style={styles.statusInfo}>
            <Text style={styles.cardTitle}>Security device</Text>
            <Text style={styles.muted}>
              {deviceStatus?.last_seen
                ? `Last seen ${new Date(deviceStatus.last_seen).toLocaleString()}`
                : 'Waiting for device connection'}
            </Text>
          </View>

          <Text
            style={[
              styles.unknown,
              isOnline && { color: '#176548', backgroundColor: '#DDEFE6' },
            ]}
          >
            {deviceStatus?.status ?? 'Unknown'}
          </Text>
        </View>

        <View style={styles.divider} />

        <View style={styles.statusRow}>
          <View style={[styles.statusDot, { backgroundColor: doorBadge.dot }]} />

          <View style={styles.statusInfo}>
            <Text style={styles.cardTitle}>Home Door</Text>
            <Text style={styles.muted}>
              {deviceStatus?.door_updated_at
                ? `Updated ${new Date(deviceStatus.door_updated_at).toLocaleTimeString()}`
                : 'Waiting for reed sensor reading'}
            </Text>
          </View>

          <Text
            style={[
              styles.unknown,
              { color: doorBadge.color, backgroundColor: doorBadge.bg },
            ]}
          >
            {doorBadge.label}
          </Text>
        </View>

        <View style={styles.divider} />

        <View style={styles.footerRow}>
          <Text style={styles.muted}>
            {deviceStatus?.firmware
              ? `Firmware ${deviceStatus.firmware}`
              : 'Device status will appear here when connected.'}
          </Text>
          <Pressable
            style={[styles.silenceGhostBtn, silencing && { opacity: 0.6 }]}
            onPress={() => void onSilenceAlarm()}
            disabled={silencing}
          >
            <Text style={styles.silenceGhostText}>
              {silencing ? 'Silencing…' : 'Silence Buzzer'}
            </Text>
          </Pressable>
        </View>
      </View>
      {apiError !== null && (
        <Text style={styles.errorText}>{apiError}</Text>
      )}

      {/* Security Mode */}
      <Text style={styles.heading}>Security Mode</Text>
      <Text style={styles.muted}>
        Choose a mode to protect your rental room.
      </Text>

      <View style={styles.modeRow}>
        <Pressable
          style={({ pressed }) => [
            styles.modeCard,
            styles.homeMode,
            selectedMode === 'Home' && styles.selectedHome,
            pressed && styles.pressedMode,
          ]}
          onPress={() => void selectMode('Home')}
          accessibilityRole="button"
          accessibilityLabel="Select Home Mode"
          accessibilityState={{ selected: selectedMode === 'Home' }}
        >
          <Text style={styles.modeIcon}>⌂</Text>
          <Text style={styles.modeTitle}>Home Mode</Text>
          <Text style={styles.modeDescription}>
            {selectedMode === 'Home'
              ? 'Selected'
              : 'Disarmed — you are home; visitors are ignored.'}
          </Text>
        </Pressable>

        <Pressable
          style={({ pressed }) => [
            styles.modeCard,
            styles.awayMode,
            selectedMode === 'Away' && styles.selectedAway,
            pressed && styles.pressedMode,
          ]}
          onPress={() => void selectMode('Away')}
          accessibilityRole="button"
          accessibilityLabel="Select Away Mode"
          accessibilityState={{ selected: selectedMode === 'Away' }}
        >
          <Text style={styles.modeIcon}>◈</Text>
          <Text style={styles.modeTitle}>Away Mode</Text>
          <Text style={styles.modeDescription}>
            {selectedMode === 'Away'
              ? 'Selected'
              : 'Armed — leaving; door opens trigger verification.'}
          </Text>
        </Pressable>
      </View>

      {selectedMode !== null && (
        <View style={styles.selectionNotice}>
          <Text style={styles.selectionTitle}>
            {selectedMode} Mode Selected
          </Text>
          <Text style={styles.muted}>
            This mode is saved to the shared database and will be read
            by the security device.
          </Text>
        </View>
      )}

      {/* Quick Bluetooth Control Shortcut */}
      <Pressable
        style={({ pressed }) => [styles.listCard, { marginTop: 0, marginBottom: 22 }, pressed && styles.pressedCard]}
        onPress={() => router.push('/device-ble' as Href)}
        accessibilityRole="button"
      >
        <Text style={styles.listIcon}>ᛒ</Text>
        <View style={styles.listInfo}>
          <Text style={styles.cardTitle}>Bluetooth Control &amp; Offline Setup</Text>
          <Text style={styles.muted}>
            Instant offline arm/disarm, silence buzzer, Wi-Fi setup &amp; LAN face preview.
          </Text>
        </View>
        <Text style={styles.arrow}>›</Text>
      </Pressable>

      {/* Information */}
      <View style={styles.notice}>
        <Text style={styles.noticeTitle}>Stay protected</Text>
        <Text style={styles.noticeText}>
          {'"Stay alert" "Stay vigilant" "Watch your back" "Keep your eyes open". -by sir Arlene'}
        </Text>
      </View>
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
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 26,
  },
  brand: {
    fontSize: 30,
    fontWeight: '800',
    color: '#153C32',
  },
  subtitle: {
    fontSize: 14,
    color: '#64736D',
    marginTop: 4,
  },
  shield: {
    width: 52,
    height: 52,
    borderRadius: 17,
    backgroundColor: '#DDEFE6',
    alignItems: 'center',
    justifyContent: 'center',
  },
  shieldText: {
    color: '#176548',
    fontSize: 19,
    fontWeight: '800',
  },
  statusCard: {
    backgroundColor: '#FFFFFF',
    padding: 18,
    borderRadius: 20,
    marginBottom: 26,
    borderWidth: 1,
    borderColor: '#E5EBE7',
  },
  sectionLabel: {
    color: '#78877F',
    fontSize: 11,
    fontWeight: '800',
    letterSpacing: 1.2,
    marginBottom: 16,
  },
  statusRow: {
    flexDirection: 'row',
    alignItems: 'center',
    marginBottom: 15,
  },
  statusDot: {
    width: 11,
    height: 11,
    borderRadius: 6,
    backgroundColor: '#D6A13D',
    marginRight: 11,
  },
  statusInfo: {
    flex: 1,
  },
  cardTitle: {
    fontSize: 15,
    fontWeight: '700',
    color: '#24372F',
  },
  muted: {
    color: '#78877F',
    fontSize: 12,
    lineHeight: 19,
    marginTop: 4,
  },
  unknown: {
    color: '#93681D',
    backgroundColor: '#FFF3D8',
    paddingHorizontal: 9,
    paddingVertical: 5,
    borderRadius: 8,
    fontSize: 11,
    fontWeight: '700',
  },
  errorText: {
    color: '#A33F3F',
    fontSize: 12,
    lineHeight: 18,
    marginBottom: 20,
  },
  divider: {
    height: 1,
    backgroundColor: '#E9EEEB',
    marginBottom: 10,
  },
  footerRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 10,
  },
  alarmBanner: {
    backgroundColor: '#B43232',
    borderRadius: 18,
    padding: 18,
    marginBottom: 22,
  },
  alarmBannerTitle: {
    color: '#FFFFFF',
    fontSize: 16,
    fontWeight: '900',
    letterSpacing: 0.6,
  },
  alarmBannerText: {
    color: '#FDE6E6',
    fontSize: 12,
    lineHeight: 18,
    marginTop: 4,
    marginBottom: 12,
  },
  silencePrimaryBtn: {
    backgroundColor: '#FFFFFF',
    borderRadius: 12,
    paddingVertical: 12,
    alignItems: 'center',
  },
  silencePrimaryText: {
    color: '#B43232',
    fontSize: 14,
    fontWeight: '900',
  },
  silenceGhostBtn: {
    backgroundColor: '#FCE9E3',
    borderRadius: 9,
    paddingHorizontal: 11,
    paddingVertical: 6,
  },
  silenceGhostText: {
    color: '#B43232',
    fontSize: 11,
    fontWeight: '800',
  },
  heading: {
    fontSize: 19,
    fontWeight: '800',
    color: '#20392F',
    marginBottom: 5,
  },
  modeRow: {
    flexDirection: 'row',
    gap: 12,
    marginTop: 16,
    marginBottom: 22,
  },
  modeCard: {
    flex: 1,
    padding: 16,
    borderRadius: 18,
    minHeight: 145,
    justifyContent: 'center',
    borderWidth: 2,
    borderColor: 'transparent',
  },
  homeMode: {
    backgroundColor: '#DDEFE6',
  },
  awayMode: {
    backgroundColor: '#FBE9D5',
  },
  selectedHome: {
    borderColor: '#287252',
  },
  selectedAway: {
    borderColor: '#C47A22',
  },
  pressedMode: {
    opacity: 0.75,
  },
  modeIcon: {
    fontSize: 27,
    marginBottom: 12,
    color: '#245B45',
  },
  modeTitle: {
    fontSize: 15,
    fontWeight: '800',
    color: '#20392F',
  },
  modeDescription: {
    fontSize: 12,
    color: '#64736D',
    marginTop: 5,
  },
  selectionNotice: {
    backgroundColor: '#FFFFFF',
    borderRadius: 15,
    padding: 16,
    marginBottom: 22,
    borderWidth: 1,
    borderColor: '#DDE7E1',
  },
  selectionTitle: {
    fontSize: 15,
    fontWeight: '800',
    color: '#245B45',
    marginBottom: 5,
  },
  notice: {
    backgroundColor: '#203F35',
    padding: 18,
    borderRadius: 18,
    marginBottom: 26,
  },
  noticeTitle: {
    fontSize: 16,
    color: '#FFFFFF',
    fontWeight: '800',
    marginBottom: 6,
  },
  noticeText: {
    color: '#D2E1D9',
    fontSize: 12,
    lineHeight: 20,
    marginTop: 4,
  },
  listCard: {
    backgroundColor: '#FFFFFF',
    borderRadius: 15,
    padding: 16,
    marginTop: 11,
    flexDirection: 'row',
    alignItems: 'center',
    borderWidth: 1,
    borderColor: '#E7ECE8',
  },
  pressedCard: {
    opacity: 0.7,
    backgroundColor: '#EAF0EC',
  },
  listIcon: {
    fontSize: 24,
    color: '#287252',
    width: 38,
  },
  listInfo: {
    flex: 1,
  },
  arrow: {
    color: '#73847B',
    fontSize: 27,
    marginLeft: 8,
  },
  footer: {
    textAlign: 'center',
    color: '#93A098',
    fontSize: 11,
    marginTop: 28,
  },
});

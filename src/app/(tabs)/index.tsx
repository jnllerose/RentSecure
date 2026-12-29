import { Ionicons } from '@expo/vector-icons';
import { router, useFocusEffect, type Href } from 'expo-router';
import { useCallback, useMemo, useState } from 'react';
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
import { useAppTheme, type AppColors } from '@/lib/theme-context';

export default function HomeScreen() {
  const { colors, isDark, toggleTheme } = useAppTheme();
  const styles = useMemo(() => createStyles(colors), [colors]);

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
        error instanceof Error
          ? error.message
          : 'Please try again or use Bluetooth Control.'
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
      ? {
          label: 'Open',
          color: colors.danger,
          bg: colors.dangerSoft,
          dot: colors.danger,
        }
      : doorOpen === false
        ? {
            label: 'Closed',
            color: colors.primarySoftText,
            bg: colors.primarySoft,
            dot: colors.primary,
          }
        : {
            label: 'Unknown',
            color: colors.warningText,
            bg: colors.warningSoft,
            dot: colors.warning,
          };

  return (
    <ScrollView
      style={styles.container}
      contentContainerStyle={styles.content}
      showsVerticalScrollIndicator={false}
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => void onRefresh()}
          tintColor={colors.primary}
        />
      }
    >
      {/* Header */}
      <View style={styles.header}>
        <View>
          <Text style={styles.brand}>RentSecure</Text>
          <Text style={styles.subtitle}>Your room, protected.</Text>
        </View>
        <Pressable
          style={({ pressed }) => [
            styles.themeBtn,
            pressed && { opacity: 0.7 },
          ]}
          onPress={toggleTheme}
          accessibilityRole="button"
          accessibilityLabel={
            isDark ? 'Switch to Light Mode' : 'Switch to Dark Mode'
          }
        >
          <Ionicons
            name={isDark ? 'sunny-outline' : 'moon-outline'}
            size={20}
            color={colors.brand}
          />
        </Pressable>
      </View>

      {/* Active Alarm Banner (only visible when siren is sounding) */}
      {alarmActive && (
        <View style={styles.alarmBanner}>
          <View style={styles.alarmHeaderRow}>
            <Ionicons name="warning" size={20} color="#FFFFFF" />
            <Text style={styles.alarmBannerTitle}>ALARM SOUNDING</Text>
          </View>
          <Text style={styles.alarmBannerText}>
            The security siren is currently active on your RentSecure Pi.
          </Text>
          <Pressable
            style={[styles.silencePrimaryBtn, silencing && { opacity: 0.65 }]}
            onPress={() => void onSilenceAlarm()}
            disabled={silencing}
          >
            <Ionicons name="volume-mute" size={18} color="#B43232" />
            <Text style={styles.silencePrimaryText}>
              {silencing ? 'Silencing…' : 'Silence Buzzer Now'}
            </Text>
          </Pressable>
        </View>
      )}

      {/* Device Status Card */}
      <View style={styles.statusCard}>
        <View style={styles.cardHeaderRow}>
          <Text style={styles.sectionLabel}>DEVICE STATUS</Text>
          <Pressable
            style={styles.manageChip}
            onPress={() => router.push('/devices')}
          >
            <Text style={styles.manageChipText}>Manage</Text>
            <Ionicons
              name="chevron-forward"
              size={13}
              color={colors.primary}
            />
          </Pressable>
        </View>

        <View style={styles.statusRow}>
          <View
            style={[
              styles.rowIconWrap,
              {
                backgroundColor: isOnline
                  ? colors.primarySoft
                  : colors.warningSoft,
              },
            ]}
          >
            <Ionicons
              name="hardware-chip-outline"
              size={19}
              color={isOnline ? colors.primary : colors.warningText}
            />
          </View>

          <View style={styles.statusInfo}>
            <Text style={styles.cardTitle}>Security Device</Text>
            <Text style={styles.muted}>
              {deviceStatus?.last_seen
                ? `Last seen ${new Date(deviceStatus.last_seen).toLocaleTimeString([], {
                    hour: 'numeric',
                    minute: '2-digit',
                  })}`
                : 'Waiting for device connection'}
            </Text>
          </View>

          <View
            style={[
              styles.statusPill,
              {
                backgroundColor: isOnline
                  ? colors.primarySoft
                  : colors.warningSoft,
              },
            ]}
          >
            <View
              style={[
                styles.pillDot,
                { backgroundColor: isOnline ? colors.primary : colors.warning },
              ]}
            />
            <Text
              style={[
                styles.statusPillText,
                {
                  color: isOnline ? colors.primarySoftText : colors.warningText,
                },
              ]}
            >
              {deviceStatus?.status ?? 'Unknown'}
            </Text>
          </View>
        </View>

        <View style={styles.divider} />

        <View style={styles.statusRow}>
          <View style={[styles.rowIconWrap, { backgroundColor: doorBadge.bg }]}>
            <Ionicons
              name={doorOpen === true ? 'lock-open-outline' : 'lock-closed-outline'}
              size={19}
              color={doorBadge.color}
            />
          </View>

          <View style={styles.statusInfo}>
            <Text style={styles.cardTitle}>Home Door</Text>
            <Text style={styles.muted}>
              {deviceStatus?.door_updated_at
                ? `Updated ${new Date(deviceStatus.door_updated_at).toLocaleTimeString([], {
                    hour: 'numeric',
                    minute: '2-digit',
                  })}`
                : 'Waiting for reed sensor reading'}
            </Text>
          </View>

          <View style={[styles.statusPill, { backgroundColor: doorBadge.bg }]}>
            <View style={[styles.pillDot, { backgroundColor: doorBadge.dot }]} />
            <Text style={[styles.statusPillText, { color: doorBadge.color }]}>
              {doorBadge.label}
            </Text>
          </View>
        </View>

        <View style={styles.divider} />

        <View style={styles.footerMetaRow}>
          <Ionicons
            name="code-slash-outline"
            size={14}
            color={colors.muted}
          />
          <Text style={styles.footerMetaText}>
            {deviceStatus?.firmware
              ? `Firmware v${deviceStatus.firmware}`
              : 'Device status will appear here when connected'}
          </Text>
        </View>
      </View>

      {apiError !== null && (
        <View style={styles.errorBox}>
          <Ionicons name="alert-circle-outline" size={16} color={colors.danger} />
          <Text style={styles.errorText}>{apiError}</Text>
        </View>
      )}

      {/* Security Mode */}
      <Text style={styles.heading}>Security Mode</Text>
      <Text style={styles.sectionSub}>
        Choose how your room is monitored right now.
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
          <View style={styles.modeTopRow}>
            <View style={styles.homeIconBadge}>
              <Ionicons
                name="home"
                size={20}
                color={colors.primarySoftText}
              />
            </View>
            {selectedMode === 'Home' && (
              <View style={styles.activeBadgeHome}>
                <Text style={styles.activeBadgeHomeText}>ACTIVE</Text>
              </View>
            )}
          </View>
          <Text style={styles.modeTitle}>Home Mode</Text>
          <Text style={styles.modeDescription}>
            Disarmed while you are in the room; door openings stay silent.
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
          <View style={styles.modeTopRow}>
            <View style={styles.awayIconBadge}>
              <Ionicons
                name="shield-checkmark"
                size={20}
                color={colors.awayText}
              />
            </View>
            {selectedMode === 'Away' && (
              <View style={styles.activeBadgeAway}>
                <Text style={styles.activeBadgeAwayText}>ACTIVE</Text>
              </View>
            )}
          </View>
          <Text style={styles.modeTitle}>Away Mode</Text>
          <Text style={styles.modeDescription}>
            Armed — door openings trigger thermal and AI face checks.
          </Text>
        </Pressable>
      </View>

      {selectedMode !== null && (
        <View style={styles.selectionNotice}>
          <Ionicons
            name={selectedMode === 'Away' ? 'shield-checkmark' : 'checkmark-circle'}
            size={18}
            color={selectedMode === 'Away' ? colors.awayBorder : colors.primary}
          />
          <View style={{ flex: 1 }}>
            <Text style={styles.selectionTitle}>
              {selectedMode === 'Away'
                ? 'Away Mode Active'
                : 'Home Mode Active'}
            </Text>
            <Text style={styles.muted}>
              {selectedMode === 'Away'
                ? '30 s exit delay on arming. Unregistered visitors trigger alarm, snapshot & 8 s video.'
                : 'Door monitoring is paused. Voice SOS remains available if enabled in Settings.'}
            </Text>
          </View>
        </View>
      )}

      {/* Quick Bluetooth Control Shortcut */}
      <Pressable
        style={({ pressed }) => [styles.listCard, pressed && styles.pressedCard]}
        onPress={() => router.push('/device-ble' as Href)}
        accessibilityRole="button"
      >
        <View style={styles.bleIconWrap}>
          <Ionicons name="bluetooth" size={20} color={colors.primary} />
        </View>
        <View style={styles.listInfo}>
          <Text style={styles.cardTitle}>Bluetooth Control &amp; Wi-Fi Setup</Text>
          <Text style={styles.muted}>
            Offline arm/disarm, silence buzzer, Wi-Fi setup &amp; ownership transfer.
          </Text>
        </View>
        <Ionicons name="chevron-forward" size={20} color={colors.muted} />
      </Pressable>

      {/* Multi-Stage Protection Overview Card */}
      <View style={styles.overviewCard}>
        <View style={styles.overviewHeader}>
          <View style={styles.overviewIcon}>
            <Ionicons name="shield-half" size={18} color="#7CE0B1" />
          </View>
          <View style={{ flex: 1 }}>
            <Text style={styles.overviewTitle}>3-Stage Intrusion Defense</Text>
            <Text style={styles.overviewSub}>
              Camera stays private until door &amp; body heat confirm entry.
            </Text>
          </View>
        </View>

        <View style={styles.pipelineList}>
          <View style={styles.pipelineStep}>
            <View style={styles.stepNum}>
              <Text style={styles.stepNumText}>1</Text>
            </View>
            <Text style={styles.stepText}>
              <Text style={styles.stepBold}>Reed Sensor</Text> — Detects door
              opening instantly in Away Mode.
            </Text>
          </View>

          <View style={styles.pipelineStep}>
            <View style={styles.stepNum}>
              <Text style={styles.stepNumText}>2</Text>
            </View>
            <Text style={styles.stepText}>
              <Text style={styles.stepBold}>AMG8833 Thermal</Text> — Verifies
              human heat signature before opening the camera.
            </Text>
          </View>

          <View style={styles.pipelineStep}>
            <View style={styles.stepNum}>
              <Text style={styles.stepNumText}>3</Text>
            </View>
            <Text style={styles.stepText}>
              <Text style={styles.stepBold}>AI Person &amp; Face</Text> —
              Auto-disarms for registered owners; alerts &amp; records intruders.
            </Text>
          </View>
        </View>
      </View>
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
    header: {
      flexDirection: 'row',
      justifyContent: 'space-between',
      alignItems: 'center',
      marginBottom: 24,
    },
    brand: {
      fontSize: 30,
      fontWeight: '800',
      color: c.brand,
      letterSpacing: -0.4,
    },
    subtitle: {
      fontSize: 14,
      color: c.muted,
      marginTop: 3,
    },
    themeBtn: {
      width: 44,
      height: 44,
      borderRadius: 14,
      backgroundColor: c.card,
      borderWidth: 1,
      borderColor: c.border,
      alignItems: 'center',
      justifyContent: 'center',
    },
    alarmBanner: {
      backgroundColor: '#B43232',
      borderRadius: 18,
      padding: 18,
      marginBottom: 20,
    },
    alarmHeaderRow: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 8,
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
      marginTop: 5,
      marginBottom: 14,
    },
    silencePrimaryBtn: {
      backgroundColor: '#FFFFFF',
      borderRadius: 12,
      paddingVertical: 12,
      flexDirection: 'row',
      gap: 8,
      alignItems: 'center',
      justifyContent: 'center',
    },
    silencePrimaryText: {
      color: '#B43232',
      fontSize: 14,
      fontWeight: '900',
    },
    statusCard: {
      backgroundColor: c.card,
      padding: 18,
      borderRadius: 20,
      marginBottom: 24,
      borderWidth: 1,
      borderColor: c.border,
    },
    cardHeaderRow: {
      flexDirection: 'row',
      justifyContent: 'space-between',
      alignItems: 'center',
      marginBottom: 16,
    },
    sectionLabel: {
      color: c.muted,
      fontSize: 11,
      fontWeight: '800',
      letterSpacing: 1.2,
    },
    manageChip: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 2,
      paddingHorizontal: 9,
      paddingVertical: 4,
      borderRadius: 8,
      backgroundColor: c.primarySoft,
    },
    manageChipText: {
      color: c.primarySoftText,
      fontSize: 11,
      fontWeight: '800',
    },
    statusRow: {
      flexDirection: 'row',
      alignItems: 'center',
      marginBottom: 14,
    },
    rowIconWrap: {
      width: 40,
      height: 40,
      borderRadius: 12,
      alignItems: 'center',
      justifyContent: 'center',
      marginRight: 12,
    },
    statusInfo: {
      flex: 1,
      paddingRight: 8,
    },
    cardTitle: {
      fontSize: 15,
      fontWeight: '700',
      color: c.text,
    },
    muted: {
      color: c.muted,
      fontSize: 12,
      lineHeight: 18,
      marginTop: 2,
    },
    statusPill: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 6,
      paddingHorizontal: 10,
      paddingVertical: 5,
      borderRadius: 9,
    },
    pillDot: {
      width: 7,
      height: 7,
      borderRadius: 4,
    },
    statusPillText: {
      fontSize: 11,
      fontWeight: '800',
    },
    divider: {
      height: 1,
      backgroundColor: c.divider,
      marginBottom: 14,
    },
    footerMetaRow: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 7,
    },
    footerMetaText: {
      color: c.muted,
      fontSize: 12,
      fontWeight: '600',
    },
    errorBox: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 8,
      backgroundColor: c.dangerSoft,
      borderWidth: 1,
      borderColor: c.dangerBorder,
      borderRadius: 12,
      padding: 12,
      marginBottom: 20,
    },
    errorText: {
      flex: 1,
      color: c.danger,
      fontSize: 12,
      lineHeight: 17,
      fontWeight: '600',
    },
    heading: {
      fontSize: 19,
      fontWeight: '800',
      color: c.text,
    },
    sectionSub: {
      color: c.muted,
      fontSize: 13,
      marginTop: 3,
    },
    modeRow: {
      flexDirection: 'row',
      gap: 12,
      marginTop: 15,
      marginBottom: 16,
    },
    modeCard: {
      flex: 1,
      padding: 16,
      borderRadius: 18,
      minHeight: 152,
      justifyContent: 'space-between',
      borderWidth: 2,
      borderColor: 'transparent',
    },
    homeMode: {
      backgroundColor: c.primarySoft,
    },
    awayMode: {
      backgroundColor: c.awaySoft,
    },
    selectedHome: {
      borderColor: c.primary,
    },
    selectedAway: {
      borderColor: c.awayBorder,
    },
    pressedMode: {
      opacity: 0.78,
    },
    modeTopRow: {
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
      marginBottom: 14,
    },
    homeIconBadge: {
      width: 38,
      height: 38,
      borderRadius: 12,
      backgroundColor: c.card,
      alignItems: 'center',
      justifyContent: 'center',
    },
    awayIconBadge: {
      width: 38,
      height: 38,
      borderRadius: 12,
      backgroundColor: c.card,
      alignItems: 'center',
      justifyContent: 'center',
    },
    activeBadgeHome: {
      backgroundColor: c.primary,
      paddingHorizontal: 7,
      paddingVertical: 3,
      borderRadius: 6,
    },
    activeBadgeHomeText: {
      color: '#FFFFFF',
      fontSize: 9,
      fontWeight: '900',
      letterSpacing: 0.6,
    },
    activeBadgeAway: {
      backgroundColor: c.awayBorder,
      paddingHorizontal: 7,
      paddingVertical: 3,
      borderRadius: 6,
    },
    activeBadgeAwayText: {
      color: '#FFFFFF',
      fontSize: 9,
      fontWeight: '900',
      letterSpacing: 0.6,
    },
    modeTitle: {
      fontSize: 15,
      fontWeight: '800',
      color: c.text,
    },
    modeDescription: {
      fontSize: 12,
      color: c.textSecondary,
      lineHeight: 17,
      marginTop: 5,
    },
    selectionNotice: {
      flexDirection: 'row',
      alignItems: 'flex-start',
      gap: 10,
      backgroundColor: c.card,
      borderRadius: 15,
      padding: 14,
      marginBottom: 16,
      borderWidth: 1,
      borderColor: c.border,
    },
    selectionTitle: {
      fontSize: 14,
      fontWeight: '800',
      color: c.text,
      marginBottom: 2,
    },
    listCard: {
      backgroundColor: c.card,
      borderRadius: 16,
      padding: 15,
      marginBottom: 20,
      flexDirection: 'row',
      alignItems: 'center',
      borderWidth: 1,
      borderColor: c.border,
    },
    pressedCard: {
      opacity: 0.78,
      backgroundColor: c.pressed,
    },
    bleIconWrap: {
      width: 42,
      height: 42,
      borderRadius: 13,
      backgroundColor: c.primarySoft,
      alignItems: 'center',
      justifyContent: 'center',
      marginRight: 13,
    },
    listInfo: {
      flex: 1,
      paddingRight: 8,
    },
    overviewCard: {
      backgroundColor: c.heroBg,
      borderWidth: 1,
      borderColor: c.heroBorder,
      padding: 18,
      borderRadius: 20,
      marginBottom: 12,
    },
    overviewHeader: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 12,
      marginBottom: 14,
    },
    overviewIcon: {
      width: 38,
      height: 38,
      borderRadius: 11,
      backgroundColor: 'rgba(124, 224, 177, 0.14)',
      alignItems: 'center',
      justifyContent: 'center',
    },
    overviewTitle: {
      fontSize: 15,
      color: c.heroText,
      fontWeight: '800',
    },
    overviewSub: {
      color: c.heroSub,
      fontSize: 12,
      marginTop: 2,
    },
    pipelineList: {
      gap: 10,
    },
    pipelineStep: {
      flexDirection: 'row',
      alignItems: 'flex-start',
      gap: 10,
    },
    stepNum: {
      width: 20,
      height: 20,
      borderRadius: 10,
      backgroundColor: 'rgba(124, 224, 177, 0.2)',
      alignItems: 'center',
      justifyContent: 'center',
      marginTop: 1,
    },
    stepNumText: {
      color: '#7CE0B1',
      fontSize: 11,
      fontWeight: '900',
    },
    stepText: {
      flex: 1,
      color: c.heroSub,
      fontSize: 12,
      lineHeight: 18,
    },
    stepBold: {
      color: c.heroText,
      fontWeight: '800',
    },
  });

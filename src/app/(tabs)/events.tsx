import { Ionicons } from '@expo/vector-icons';
import { useFocusEffect } from 'expo-router';
import { useVideoPlayer, VideoView } from 'expo-video';
import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  Image,
  Modal,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { api, type EventType, type SecurityEvent } from '@/lib/api';
import { downloadMediaToGallery } from '@/lib/media-download';
import { useAppTheme, type AppColors } from '@/lib/theme-context';

type FilterType = 'All' | EventType;

const filters: FilterType[] = [
  'All',
  'Intrusion',
  'Voice SOS',
  'Device Status',
];

type FullscreenImageData = {
  url: string;
  objectKey: string;
  title: string;
  subtitle: string;
};

function MediaImage({
  objectKey,
  title,
  subtitle,
  onOpenFullscreen,
  colors,
}: {
  objectKey: string;
  title: string;
  subtitle: string;
  onOpenFullscreen: (data: FullscreenImageData) => void;
  colors: AppColors;
}) {
  const [url, setUrl] = useState<string | null>(null);
  const [downloading, setDownloading] = useState(false);

  useEffect(() => {
    let active = true;
    api
      .getMediaUrl(objectKey)
      .then((r) => {
        if (active) setUrl(r.url);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [objectKey]);

  async function onDownload() {
    if (!url || downloading) return;
    setDownloading(true);
    try {
      const res = await downloadMediaToGallery(url, objectKey, 'image');
      Alert.alert(
        'Image Saved',
        res.savedToGallery
          ? 'Snapshot saved to your device gallery.'
          : 'Snapshot opened for download.'
      );
    } catch (error) {
      Alert.alert(
        'Download Failed',
        error instanceof Error ? error.message : 'Could not save snapshot.'
      );
    } finally {
      setDownloading(false);
    }
  }

  if (!url) return null;

  return (
    <View style={mediaStyles.wrap}>
      <Pressable
        onPress={() => onOpenFullscreen({ url, objectKey, title, subtitle })}
        style={mediaStyles.imageFrame}
        accessibilityRole="button"
        accessibilityLabel="View snapshot full screen"
      >
        <Image source={{ uri: url }} style={mediaStyles.mediaImage} />
        <View style={mediaStyles.expandBadge}>
          <Ionicons name="expand-outline" size={14} color="#FFFFFF" />
          <Text style={mediaStyles.expandBadgeText}>Full screen</Text>
        </View>
      </Pressable>

      <View style={mediaStyles.mediaActionRow}>
        <Text style={[mediaStyles.caption, { color: colors.muted }]}>
          Event snapshot
        </Text>
        <View style={mediaStyles.actionBtns}>
          <Pressable
            style={[
              mediaStyles.actionChip,
              {
                backgroundColor: colors.cardAlt,
                borderColor: colors.border,
              },
            ]}
            onPress={() =>
              onOpenFullscreen({ url, objectKey, title, subtitle })
            }
          >
            <Ionicons
              name="expand-outline"
              size={13}
              color={colors.textSecondary}
            />
            <Text
              style={[
                mediaStyles.actionChipText,
                { color: colors.textSecondary },
              ]}
            >
              View
            </Text>
          </Pressable>

          <Pressable
            style={[
              mediaStyles.actionChip,
              {
                backgroundColor: colors.primarySoft,
                borderColor: colors.primarySoft,
              },
              downloading && { opacity: 0.6 },
            ]}
            onPress={() => void onDownload()}
            disabled={downloading}
          >
            {downloading ? (
              <ActivityIndicator size={12} color={colors.primarySoftText} />
            ) : (
              <Ionicons
                name="download-outline"
                size={13}
                color={colors.primarySoftText}
              />
            )}
            <Text
              style={[
                mediaStyles.actionChipText,
                { color: colors.primarySoftText },
              ]}
            >
              {downloading ? 'Saving…' : 'Save Photo'}
            </Text>
          </Pressable>
        </View>
      </View>
    </View>
  );
}

function MediaVideoPlayer({
  uri,
  objectKey,
  colors,
}: {
  uri: string;
  objectKey: string;
  colors: AppColors;
}) {
  const [downloading, setDownloading] = useState(false);
  const player = useVideoPlayer(uri, (p) => {
    p.loop = false;
  });

  async function onDownload() {
    if (downloading) return;
    setDownloading(true);
    try {
      const res = await downloadMediaToGallery(uri, objectKey, 'video');
      Alert.alert(
        'Video Saved',
        res.savedToGallery
          ? '8s intrusion clip saved to your device gallery.'
          : 'Video clip opened for download.'
      );
    } catch (error) {
      Alert.alert(
        'Download Failed',
        error instanceof Error ? error.message : 'Could not save video clip.'
      );
    } finally {
      setDownloading(false);
    }
  }

  return (
    <View style={mediaStyles.wrap}>
      <VideoView
        player={player}
        style={mediaStyles.mediaVideo}
        contentFit="contain"
        nativeControls
        fullscreenOptions={{ enable: true }}
        surfaceType="textureView"
      />
      <View style={mediaStyles.mediaActionRow}>
        <Text style={[mediaStyles.caption, { color: colors.muted }]}>
          8s intrusion clip
        </Text>
        <Pressable
          style={[
            mediaStyles.actionChip,
            {
              backgroundColor: colors.primarySoft,
              borderColor: colors.primarySoft,
            },
            downloading && { opacity: 0.6 },
          ]}
          onPress={() => void onDownload()}
          disabled={downloading}
        >
          {downloading ? (
            <ActivityIndicator size={12} color={colors.primarySoftText} />
          ) : (
            <Ionicons
              name="download-outline"
              size={13}
              color={colors.primarySoftText}
            />
          )}
          <Text
            style={[
              mediaStyles.actionChipText,
              { color: colors.primarySoftText },
            ]}
          >
            {downloading ? 'Saving…' : 'Save Video'}
          </Text>
        </Pressable>
      </View>
    </View>
  );
}

function MediaVideo({
  objectKey,
  colors,
}: {
  objectKey: string;
  colors: AppColors;
}) {
  const [url, setUrl] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api
      .getMediaUrl(objectKey)
      .then((r) => {
        if (active) setUrl(r.url);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [objectKey]);

  if (!url) return null;
  return <MediaVideoPlayer uri={url} objectKey={objectKey} colors={colors} />;
}

export default function EventsScreen() {
  const { colors } = useAppTheme();
  const styles = useMemo(() => createStyles(colors), [colors]);

  const [events, setEvents] = useState<SecurityEvent[]>([]);
  const [filter, setFilter] = useState<FilterType>('All');
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [fullscreenImage, setFullscreenImage] =
    useState<FullscreenImageData | null>(null);
  const [modalSaving, setModalSaving] = useState(false);

  const loadEvents = useCallback(async (silent = false) => {
    try {
      setEvents(await api.getEvents());
    } catch (error) {
      if (!silent) {
        console.error('Failed to load security events:', error);
        Alert.alert(
          'Unable to load events',
          error instanceof Error ? error.message : 'Please try again.'
        );
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useFocusEffect(
    useCallback(() => {
      void loadEvents(false);
      const timer = setInterval(() => {
        void loadEvents(true);
      }, 5000);
      return () => clearInterval(timer);
    }, [loadEvents])
  );

  async function onRefresh() {
    setRefreshing(true);
    try {
      await loadEvents();
    } finally {
      setRefreshing(false);
    }
  }

  async function onAcknowledge(eventId: number) {
    try {
      const updated = await api.acknowledgeEvent(eventId);
      setEvents((prev) => prev.map((e) => (e.id === eventId ? updated : e)));
    } catch (error) {
      Alert.alert(
        'Error',
        error instanceof Error ? error.message : 'Could not acknowledge event.'
      );
    }
  }

  async function onSaveFullscreenImage() {
    if (!fullscreenImage || modalSaving) return;
    setModalSaving(true);
    try {
      const res = await downloadMediaToGallery(
        fullscreenImage.url,
        fullscreenImage.objectKey,
        'image'
      );
      Alert.alert(
        'Image Saved',
        res.savedToGallery
          ? 'Snapshot saved to your device gallery.'
          : 'Snapshot opened for download.'
      );
    } catch (error) {
      Alert.alert(
        'Download Failed',
        error instanceof Error ? error.message : 'Could not save snapshot.'
      );
    } finally {
      setModalSaving(false);
    }
  }

  function clearHistory() {
    Alert.alert(
      'Clear Event History?',
      'This permanently deletes all events saved for this account.',
      [
        { text: 'Cancel', style: 'cancel' },
        {
          text: 'Clear',
          style: 'destructive',
          onPress: async () => {
            try {
              await api.clearEvents();
              await loadEvents();
            } catch (error) {
              console.error('Failed to clear events:', error);
              Alert.alert(
                'Error',
                error instanceof Error
                  ? error.message
                  : 'Could not clear event history.'
              );
            }
          },
        },
      ]
    );
  }

  const visibleEvents =
    filter === 'All'
      ? events
      : events.filter((event) => event.type === filter);

  function formatDate(value: string) {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return value;
    return date.toLocaleString([], {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
    });
  }

  function getEventVisual(type: EventType): {
    icon: keyof typeof Ionicons.glyphMap;
    color: string;
  } {
    if (type === 'Intrusion') return { icon: 'warning', color: '#D65A38' };
    if (type === 'Voice SOS') return { icon: 'mic', color: '#8F5BC2' };
    return { icon: 'shield-checkmark', color: colors.primary };
  }

  return (
    <View style={styles.container}>
      <ScrollView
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
        <View style={styles.topRow}>
          <View style={styles.headingArea}>
            <Text style={styles.heading}>Event History</Text>
            <Text style={styles.subtitle}>
              Inspect snapshots, 8 s clips &amp; activity logs.
            </Text>
          </View>

          <View style={styles.countBadge}>
            <Text style={styles.countNumber}>{events.length}</Text>
            <Text style={styles.countLabel}>EVENTS</Text>
          </View>
        </View>

        <View style={styles.infoCard}>
          <View style={styles.infoHeader}>
            <Ionicons name="albums-outline" size={18} color="#7CE0B1" />
            <Text style={styles.infoTitle}>Security Timeline</Text>
          </View>
          <Text style={styles.infoText}>
            Tap any snapshot to view full screen, or use Save Photo / Save Video
            to keep evidence directly in your gallery.
          </Text>
        </View>

        <Text style={styles.sectionTitle}>Filter events</Text>

        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={styles.filterRow}
        >
          {filters.map((item) => (
            <Pressable
              key={item}
              onPress={() => setFilter(item)}
              style={[
                styles.filterButton,
                filter === item && styles.activeFilter,
              ]}
            >
              <Text
                style={[
                  styles.filterText,
                  filter === item && styles.activeFilterText,
                ]}
              >
                {item}
              </Text>
            </Pressable>
          ))}
        </ScrollView>

        <View style={styles.eventsHeader}>
          <Text style={styles.sectionTitle}>Recent activity</Text>
          {events.length > 0 && (
            <Pressable onPress={clearHistory}>
              <Text style={styles.clearText}>Clear history</Text>
            </Pressable>
          )}
        </View>

        {loading ? (
          <View style={styles.emptyCard}>
            <ActivityIndicator size="large" color={colors.primary} />
            <Text style={styles.emptyTitle}>Loading events…</Text>
          </View>
        ) : visibleEvents.length === 0 ? (
          <View style={styles.emptyCard}>
            <Ionicons
              name="time-outline"
              size={34}
              color={colors.muted}
              style={{ marginBottom: 10 }}
            />
            <Text style={styles.emptyTitle}>No events found</Text>
            <Text style={styles.emptyText}>
              {filter === 'All'
                ? 'Your security events will appear here when recorded.'
                : `There are no ${filter} events yet.`}
            </Text>
          </View>
        ) : (
          visibleEvents.map((event) => {
            const visual = getEventVisual(event.type);
            const formattedDate = formatDate(event.created_at);
            return (
              <View key={event.id} style={styles.eventCard}>
                <View style={styles.cardTopRow}>
                  <View
                    style={[
                      styles.eventIcon,
                      { backgroundColor: visual.color + '20' },
                    ]}
                  >
                    <Ionicons
                      name={visual.icon}
                      size={20}
                      color={visual.color}
                    />
                  </View>

                  <View style={{ flex: 1 }}>
                    <Text style={styles.eventTitle}>{event.title}</Text>
                    <View style={styles.metaLine}>
                      <Text style={[styles.eventType, { color: visual.color }]}>
                        {event.type}
                      </Text>
                      <Text style={styles.metaDot}>·</Text>
                      <Text style={styles.eventDate}>{formattedDate}</Text>
                    </View>
                  </View>
                </View>

                <Text style={styles.eventDetails}>{event.details}</Text>

                {event.image_url != null &&
                  !event.image_url.endsWith('.mp4') && (
                    <MediaImage
                      objectKey={event.image_url}
                      title={event.title}
                      subtitle={formattedDate}
                      onOpenFullscreen={setFullscreenImage}
                      colors={colors}
                    />
                  )}

                {event.video_url != null ? (
                  <MediaVideo objectKey={event.video_url} colors={colors} />
                ) : event.image_url != null &&
                  event.image_url.endsWith('.mp4') ? (
                  <MediaVideo objectKey={event.image_url} colors={colors} />
                ) : null}

                {(event.type === 'Intrusion' || event.type === 'Voice SOS') && (
                  <View style={styles.ackRow}>
                    {event.acknowledged_at ? (
                      <View style={styles.ackBadge}>
                        <Ionicons
                          name="checkmark-circle"
                          size={14}
                          color={colors.primarySoftText}
                        />
                        <Text style={styles.ackBadgeText}>
                          Acknowledged (Safe)
                        </Text>
                      </View>
                    ) : (
                      <Pressable
                        style={({ pressed }) => [
                          styles.ackButton,
                          pressed && { opacity: 0.78 },
                        ]}
                        onPress={() => void onAcknowledge(event.id)}
                      >
                        <Ionicons
                          name="shield-checkmark-outline"
                          size={15}
                          color="#FFFFFF"
                        />
                        <Text style={styles.ackButtonText}>
                          I&apos;m safe · Silence buzzer &amp; stop SMS
                        </Text>
                      </Pressable>
                    )}
                  </View>
                )}
              </View>
            );
          })
        )}

        <Text style={styles.footer}>RentSecure • Shared event records</Text>
      </ScrollView>

      {/* Full-Screen Snapshot Viewer Modal */}
      <Modal
        visible={fullscreenImage !== null}
        transparent
        animationType="fade"
        statusBarTranslucent
        onRequestClose={() => setFullscreenImage(null)}
      >
        <View style={[styles.modalBackdrop, { backgroundColor: colors.overlay }]}>
          <View style={styles.modalHeader}>
            <View style={{ flex: 1, paddingRight: 12 }}>
              <Text style={styles.modalTitle} numberOfLines={1}>
                {fullscreenImage?.title}
              </Text>
              <Text style={styles.modalSub}>{fullscreenImage?.subtitle}</Text>
            </View>

            <Pressable
              style={[styles.modalIconBtn, modalSaving && { opacity: 0.6 }]}
              onPress={() => void onSaveFullscreenImage()}
              disabled={modalSaving}
              accessibilityRole="button"
              accessibilityLabel="Save image to gallery"
            >
              {modalSaving ? (
                <ActivityIndicator size="small" color="#FFFFFF" />
              ) : (
                <Ionicons name="download-outline" size={20} color="#FFFFFF" />
              )}
            </Pressable>

            <Pressable
              style={styles.modalIconBtn}
              onPress={() => setFullscreenImage(null)}
              accessibilityRole="button"
              accessibilityLabel="Close full screen viewer"
            >
              <Ionicons name="close" size={22} color="#FFFFFF" />
            </Pressable>
          </View>

          <View style={styles.modalImageWrap}>
            {fullscreenImage && (
              <Image
                source={{ uri: fullscreenImage.url }}
                style={styles.modalImage}
                resizeMode="contain"
              />
            )}
          </View>

          <View style={styles.modalFooter}>
            <Pressable
              style={[styles.modalSavePill, modalSaving && { opacity: 0.65 }]}
              onPress={() => void onSaveFullscreenImage()}
              disabled={modalSaving}
            >
              {modalSaving ? (
                <ActivityIndicator size="small" color="#FFFFFF" />
              ) : (
                <Ionicons name="download-outline" size={18} color="#FFFFFF" />
              )}
              <Text style={styles.modalSaveText}>
                {modalSaving ? 'Saving to Gallery…' : 'Save Photo to Gallery'}
              </Text>
            </Pressable>
          </View>
        </View>
      </Modal>
    </View>
  );
}

const mediaStyles = StyleSheet.create({
  wrap: {
    marginTop: 12,
  },
  imageFrame: {
    position: 'relative',
    borderRadius: 12,
    overflow: 'hidden',
    backgroundColor: '#0F1420',
  },
  mediaImage: {
    width: '100%',
    height: 185,
  },
  expandBadge: {
    position: 'absolute',
    right: 10,
    bottom: 10,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 5,
    backgroundColor: 'rgba(10, 18, 15, 0.76)',
    paddingHorizontal: 9,
    paddingVertical: 5,
    borderRadius: 8,
  },
  expandBadgeText: {
    color: '#FFFFFF',
    fontSize: 11,
    fontWeight: '700',
  },
  mediaVideo: {
    width: '100%',
    height: 210,
    borderRadius: 12,
    backgroundColor: '#0F1420',
  },
  mediaActionRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginTop: 8,
    gap: 8,
  },
  caption: {
    fontSize: 11,
    fontWeight: '700',
  },
  actionBtns: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 7,
  },
  actionChip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 5,
    paddingHorizontal: 10,
    paddingVertical: 6,
    borderRadius: 9,
    borderWidth: 1,
  },
  actionChipText: {
    fontSize: 11,
    fontWeight: '800',
  },
});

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
    topRow: {
      flexDirection: 'row',
      justifyContent: 'space-between',
      alignItems: 'center',
      marginBottom: 20,
    },
    headingArea: {
      flex: 1,
      paddingRight: 10,
    },
    heading: {
      fontSize: 30,
      fontWeight: '800',
      color: c.brand,
      letterSpacing: -0.4,
    },
    subtitle: {
      color: c.muted,
      fontSize: 13,
      marginTop: 4,
    },
    countBadge: {
      minWidth: 66,
      height: 64,
      paddingHorizontal: 10,
      borderRadius: 18,
      backgroundColor: c.primarySoft,
      alignItems: 'center',
      justifyContent: 'center',
    },
    countNumber: {
      color: c.primarySoftText,
      fontSize: 22,
      fontWeight: '800',
    },
    countLabel: {
      color: c.primary,
      fontSize: 9,
      fontWeight: '800',
      letterSpacing: 0.6,
      marginTop: 1,
    },
    infoCard: {
      backgroundColor: c.heroBg,
      borderWidth: 1,
      borderColor: c.heroBorder,
      padding: 16,
      borderRadius: 18,
      marginBottom: 22,
    },
    infoHeader: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 8,
      marginBottom: 6,
    },
    infoTitle: {
      color: c.heroText,
      fontSize: 15,
      fontWeight: '800',
    },
    infoText: {
      color: c.heroSub,
      fontSize: 12,
      lineHeight: 19,
    },
    sectionTitle: {
      color: c.text,
      fontSize: 17,
      fontWeight: '800',
    },
    filterRow: {
      gap: 8,
      paddingTop: 12,
      paddingBottom: 20,
    },
    filterButton: {
      paddingHorizontal: 14,
      paddingVertical: 9,
      borderRadius: 11,
      backgroundColor: c.card,
      borderWidth: 1,
      borderColor: c.border,
    },
    activeFilter: {
      backgroundColor: c.primary,
      borderColor: c.primary,
    },
    filterText: {
      color: c.textSecondary,
      fontSize: 12,
      fontWeight: '700',
    },
    activeFilterText: {
      color: '#FFFFFF',
    },
    eventsHeader: {
      flexDirection: 'row',
      justifyContent: 'space-between',
      alignItems: 'center',
      marginBottom: 12,
    },
    clearText: {
      color: c.danger,
      fontSize: 12,
      fontWeight: '700',
    },
    emptyCard: {
      alignItems: 'center',
      justifyContent: 'center',
      padding: 30,
      borderRadius: 18,
      backgroundColor: c.card,
      borderWidth: 1,
      borderColor: c.border,
    },
    emptyTitle: {
      color: c.text,
      fontSize: 16,
      fontWeight: '800',
    },
    emptyText: {
      color: c.muted,
      fontSize: 12,
      lineHeight: 19,
      textAlign: 'center',
      marginTop: 6,
    },
    eventCard: {
      backgroundColor: c.card,
      borderRadius: 18,
      padding: 15,
      marginBottom: 13,
      borderWidth: 1,
      borderColor: c.border,
    },
    cardTopRow: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 12,
    },
    eventIcon: {
      width: 42,
      height: 42,
      borderRadius: 13,
      alignItems: 'center',
      justifyContent: 'center',
    },
    eventTitle: {
      color: c.text,
      fontSize: 14,
      fontWeight: '800',
    },
    metaLine: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 6,
      marginTop: 3,
      flexWrap: 'wrap',
    },
    eventType: {
      fontSize: 11,
      fontWeight: '800',
    },
    metaDot: {
      color: c.muted,
      fontSize: 11,
    },
    eventDate: {
      color: c.muted,
      fontSize: 11,
    },
    eventDetails: {
      color: c.textSecondary,
      fontSize: 12,
      lineHeight: 19,
      marginTop: 10,
    },
    ackRow: {
      marginTop: 12,
      alignItems: 'flex-start',
    },
    ackButton: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 6,
      backgroundColor: c.primary,
      paddingHorizontal: 13,
      paddingVertical: 8,
      borderRadius: 10,
    },
    ackButtonText: {
      color: '#FFFFFF',
      fontSize: 12,
      fontWeight: '700',
    },
    ackBadge: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 5,
      backgroundColor: c.primarySoft,
      paddingHorizontal: 10,
      paddingVertical: 5,
      borderRadius: 8,
    },
    ackBadgeText: {
      color: c.primarySoftText,
      fontSize: 11,
      fontWeight: '800',
    },
    footer: {
      color: c.muted,
      fontSize: 11,
      textAlign: 'center',
      marginTop: 20,
    },
    modalBackdrop: {
      flex: 1,
      justifyContent: 'space-between',
      paddingTop: 48,
      paddingBottom: 32,
      paddingHorizontal: 16,
    },
    modalHeader: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 10,
    },
    modalTitle: {
      color: '#FFFFFF',
      fontSize: 16,
      fontWeight: '800',
    },
    modalSub: {
      color: 'rgba(255,255,255,0.72)',
      fontSize: 12,
      marginTop: 2,
    },
    modalIconBtn: {
      width: 40,
      height: 40,
      borderRadius: 20,
      backgroundColor: 'rgba(255,255,255,0.14)',
      alignItems: 'center',
      justifyContent: 'center',
    },
    modalImageWrap: {
      flex: 1,
      justifyContent: 'center',
      alignItems: 'center',
      marginVertical: 16,
    },
    modalImage: {
      width: '100%',
      height: '100%',
    },
    modalFooter: {
      alignItems: 'center',
    },
    modalSavePill: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 8,
      backgroundColor: '#226E4E',
      paddingHorizontal: 22,
      paddingVertical: 13,
      borderRadius: 14,
    },
    modalSaveText: {
      color: '#FFFFFF',
      fontSize: 14,
      fontWeight: '800',
    },
  });

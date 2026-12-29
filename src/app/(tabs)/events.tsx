
import { useFocusEffect } from 'expo-router';
import { useVideoPlayer, VideoView } from 'expo-video';
import { useCallback, useEffect, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  Image,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { api, type EventType, type SecurityEvent } from '@/lib/api';

type FilterType = 'All' | EventType;

const filters: FilterType[] = [
  'All',
  'Intrusion',
  'Voice SOS',
  'Device Status',
];

function MediaImage({ objectKey }: { objectKey: string }) {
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
  return <Image source={{ uri: url }} style={styles.mediaImage} />;
}

function MediaVideoPlayer({ uri }: { uri: string }) {
  const player = useVideoPlayer(uri, (p) => {
    p.loop = false;
  });

  return (
    <View style={styles.videoWrap}>
      <VideoView
        player={player}
        style={styles.mediaVideo}
        contentFit="contain"
        nativeControls
        fullscreenOptions={{ enable: true }}
        surfaceType="textureView"
      />
      <Text style={styles.videoCaption}>8s intrusion clip</Text>
    </View>
  );
}

function MediaVideo({ objectKey }: { objectKey: string }) {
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
  return <MediaVideoPlayer uri={url} />;
}

export default function EventsScreen() {
  const [events, setEvents] = useState<SecurityEvent[]>([]);
  const [filter, setFilter] = useState<FilterType>('All');
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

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

  function clearHistory() {
    Alert.alert(
      'Clear Event History?',
      'This permanently deletes all events saved for this app.',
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

    if (Number.isNaN(date.getTime())) {
      return value;
    }

    return date.toLocaleString([], {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
    });
  }

  function getEventIcon(type: EventType) {
    if (type === 'Intrusion') return '⚠';
    if (type === 'Voice SOS') return '☎';
    return '◉';
  }

  function getEventColor(type: EventType) {
    if (type === 'Intrusion') return '#B45335';
    if (type === 'Voice SOS') return '#7B4BA1';
    return '#287252';
  }

  return (
    <View style={styles.container}>
      <ScrollView
        contentContainerStyle={styles.content}
        showsVerticalScrollIndicator={false}
        refreshControl={
          <RefreshControl refreshing={refreshing} onRefresh={() => void onRefresh()} />
        }
      >
        <View style={styles.topRow}>
          <View style={styles.headingArea}>
            <Text style={styles.heading}>Event History</Text>
            <Text style={styles.subtitle}>
              Review recorded security events.
            </Text>
          </View>

          <View style={styles.countBadge}>
            <Text style={styles.countNumber}>{events.length}</Text>
            <Text style={styles.countLabel}>EVENTS</Text>
          </View>
        </View>

        <View style={styles.infoCard}>
          <Text style={styles.infoTitle}>Your security timeline</Text>
          <Text style={styles.infoText}>
            Events from this app and the security device are shown here.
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
            <ActivityIndicator size="large" color="#287252" />
            <Text style={styles.emptyTitle}>Loading events...</Text>
          </View>
        ) : visibleEvents.length === 0 ? (
          <View style={styles.emptyCard}>
            <Text style={styles.emptyIcon}>◷</Text>
            <Text style={styles.emptyTitle}>No events found</Text>
            <Text style={styles.emptyText}>
              {filter === 'All'
                ? 'Your security events will appear here when recorded.'
                : `There are no ${filter} events yet.`}
            </Text>
          </View>
        ) : (
          visibleEvents.map((event) => (
            <View key={event.id} style={styles.eventCard}>
              <View
                style={[
                  styles.eventIcon,
                  {
                    backgroundColor:
                      getEventColor(event.type) + '18',
                  },
                ]}
              >
                <Text
                  style={[
                    styles.eventIconText,
                    { color: getEventColor(event.type) },
                  ]}
                >
                  {getEventIcon(event.type)}
                </Text>
              </View>

              <View style={styles.eventInfo}>
                <View style={styles.eventTitleRow}>
                  <Text style={styles.eventTitle}>
                    {event.title}
                  </Text>
                </View>

                <Text style={styles.eventType}>{event.type}</Text>

                <Text style={styles.eventDetails}>
                  {event.details}
                </Text>

                {event.image_url != null && !event.image_url.endsWith('.mp4') && (
                  <MediaImage objectKey={event.image_url} />
                )}

                {event.video_url != null ? (
                  <MediaVideo objectKey={event.video_url} />
                ) : event.image_url != null && event.image_url.endsWith('.mp4') ? (
                  <MediaVideo objectKey={event.image_url} />
                ) : null}

                <Text style={styles.eventDate}>
                  {formatDate(event.created_at)}
                </Text>

                {(event.type === 'Intrusion' || event.type === 'Voice SOS') && (
                  <View style={styles.ackRow}>
                    {event.acknowledged_at ? (
                      <Text style={styles.ackBadge}>Acknowledged (Safe)</Text>
                    ) : (
                      <Pressable
                        style={styles.ackButton}
                        onPress={() => void onAcknowledge(event.id)}
                      >
                        <Text style={styles.ackButtonText}>
                          I&apos;m safe · Silence buzzer &amp; stop SMS
                        </Text>
                      </Pressable>
                    )}
                  </View>
                )}
              </View>
            </View>
          ))
        )}

        <Text style={styles.footer}>
          RentSecure • Shared event records
        </Text>
      </ScrollView>
    </View>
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
  topRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 22,
  },
  headingArea: {
    flex: 1,
    paddingRight: 10,
  },
  eyebrow: {
    fontSize: 10,
    fontWeight: '800',
    letterSpacing: 1.3,
    color: '#287252',
    marginBottom: 7,
  },
  heading: {
    fontSize: 30,
    fontWeight: '800',
    color: '#20392F',
  },
  subtitle: {
    color: '#78877F',
    fontSize: 13,
    marginTop: 5,
  },
  countBadge: {
    width: 66,
    height: 66,
    borderRadius: 19,
    backgroundColor: '#DDEFE6',
    alignItems: 'center',
    justifyContent: 'center',
  },
  countNumber: {
    color: '#176548',
    fontSize: 23,
    fontWeight: '800',
  },
  countLabel: {
    color: '#287252',
    fontSize: 9,
    fontWeight: '800',
    marginTop: 1,
  },
  infoCard: {
    backgroundColor: '#203F35',
    padding: 18,
    borderRadius: 18,
    marginBottom: 25,
  },
  infoTitle: {
    color: '#FFFFFF',
    fontSize: 16,
    fontWeight: '800',
    marginBottom: 7,
  },
  infoText: {
    color: '#D2E1D9',
    fontSize: 12,
    lineHeight: 20,
  },
  sectionTitle: {
    color: '#20392F',
    fontSize: 17,
    fontWeight: '800',
  },
  filterRow: {
    gap: 8,
    paddingTop: 13,
    paddingBottom: 23,
  },
  filterButton: {
    paddingHorizontal: 14,
    paddingVertical: 10,
    borderRadius: 12,
    backgroundColor: '#FFFFFF',
    borderWidth: 1,
    borderColor: '#E2E9E4',
  },
  activeFilter: {
    backgroundColor: '#287252',
    borderColor: '#287252',
  },
  filterText: {
    color: '#64736D',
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
    marginBottom: 13,
  },
  clearText: {
    color: '#B45335',
    fontSize: 12,
    fontWeight: '700',
  },
  emptyCard: {
    alignItems: 'center',
    justifyContent: 'center',
    padding: 28,
    borderRadius: 18,
    backgroundColor: '#FFFFFF',
    borderWidth: 1,
    borderColor: '#E7ECE8',
  },
  emptyIcon: {
    fontSize: 35,
    color: '#8A9A91',
    marginBottom: 10,
  },
  emptyTitle: {
    color: '#24372F',
    fontSize: 16,
    fontWeight: '800',
  },
  emptyText: {
    color: '#78877F',
    fontSize: 12,
    lineHeight: 19,
    textAlign: 'center',
    marginTop: 7,
  },
  eventCard: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    backgroundColor: '#FFFFFF',
    borderRadius: 17,
    padding: 15,
    marginBottom: 11,
    borderWidth: 1,
    borderColor: '#E7ECE8',
  },
  eventIcon: {
    width: 43,
    height: 43,
    borderRadius: 14,
    alignItems: 'center',
    justifyContent: 'center',
    marginRight: 12,
  },
  eventIconText: {
    fontSize: 21,
    fontWeight: '800',
  },
  eventInfo: {
    flex: 1,
  },
  eventTitleRow: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  eventTitle: {
    flex: 1,
    color: '#24372F',
    fontSize: 14,
    fontWeight: '800',
  },
  eventType: {
    color: '#287252',
    fontSize: 11,
    fontWeight: '700',
    marginTop: 5,
  },
  eventDetails: {
    color: '#64736D',
    fontSize: 12,
    lineHeight: 19,
    marginTop: 5,
  },
  eventDate: {
    color: '#8A9890',
    fontSize: 11,
    marginTop: 9,
  },
  ackRow: {
    marginTop: 10,
    alignItems: 'flex-start',
  },
  ackButton: {
    backgroundColor: '#287252',
    paddingHorizontal: 12,
    paddingVertical: 7,
    borderRadius: 9,
  },
  ackButtonText: {
    color: '#FFFFFF',
    fontSize: 12,
    fontWeight: '700',
  },
  ackBadge: {
    color: '#176548',
    backgroundColor: '#DDEFE6',
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: 8,
    fontSize: 11,
    fontWeight: '700',
  },
  mediaImage: {
    width: '100%',
    height: 160,
    borderRadius: 10,
    marginTop: 10,
    backgroundColor: '#EDF1EE',
  },
  videoWrap: {
    marginTop: 10,
  },
  mediaVideo: {
    width: '100%',
    height: 200,
    borderRadius: 10,
    backgroundColor: '#0F1420',
  },
  videoCaption: {
    color: '#78877F',
    fontSize: 11,
    fontWeight: '700',
    marginTop: 5,
  },
  testSection: {
    marginTop: 28,
    backgroundColor: '#EAF0EC',
    borderRadius: 18,
    padding: 16,
  },
  testDescription: {
    color: '#64736D',
    fontSize: 12,
    lineHeight: 19,
    marginTop: 6,
    marginBottom: 12,
  },
  testButton: {
    backgroundColor: '#FFFFFF',
    padding: 13,
    borderRadius: 12,
    marginTop: 8,
    borderWidth: 1,
    borderColor: '#DDE7E1',
  },
  disabledButton: {
    opacity: 0.6,
  },
  testButtonText: {
    textAlign: 'center',
    color: '#245B45',
    fontSize: 12,
    fontWeight: '800',
  },
  backButton: {
    backgroundColor: '#287252',
    borderRadius: 14,
    padding: 15,
    alignItems: 'center',
    marginTop: 22,
  },
  backButtonText: {
    color: '#FFFFFF',
    fontSize: 14,
    fontWeight: '800',
  },
  footer: {
    color: '#93A098',
    fontSize: 11,
    textAlign: 'center',
    marginTop: 23,
  },
});

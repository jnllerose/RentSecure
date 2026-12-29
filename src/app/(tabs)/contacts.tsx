import { Ionicons } from '@expo/vector-icons';
import { useFocusEffect } from 'expo-router';
import { useCallback, useMemo, useState } from 'react';
import {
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
import { api, type Contact } from '@/lib/api';
import { useAppTheme, type AppColors } from '@/lib/theme-context';

export default function ContactsScreen() {
  const { colors } = useAppTheme();
  const styles = useMemo(() => createStyles(colors), [colors]);

  const [contacts, setContacts] = useState<Contact[]>([]);
  const [name, setName] = useState('');
  const [phone, setPhone] = useState('');
  const [search, setSearch] = useState('');
  const [editingId, setEditingId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const loadContacts = useCallback(async () => {
    setContacts(await api.getContacts());
  }, []);

  const visibleContacts = useMemo(() => {
    const query = search.trim().toLocaleLowerCase();
    if (!query) return contacts;
    return contacts.filter(
      (contact) =>
        contact.name.toLocaleLowerCase().includes(query) ||
        contact.phone.toLocaleLowerCase().includes(query)
    );
  }, [contacts, search]);

  useFocusEffect(
    useCallback(() => {
      let active = true;
      loadContacts()
        .catch((error: unknown) => {
          console.error('Failed to load emergency contacts:', error);
          Alert.alert(
            'Unable to load contacts',
            error instanceof Error
              ? error.message
              : 'Could not load emergency contacts.'
          );
        })
        .finally(() => {
          if (active) setLoading(false);
        });

      return () => {
        active = false;
      };
    }, [loadContacts])
  );

  function clearForm() {
    setName('');
    setPhone('');
    setEditingId(null);
  }

  async function saveContact() {
    const cleanName = name.trim();
    const cleanPhone = phone.trim();
    const digits = cleanPhone.replace(/\D/g, '');

    if (!cleanName || !cleanPhone) {
      Alert.alert('Required Fields', 'Please enter a name and phone number.');
      return;
    }

    if (digits.length < 7 || digits.length > 15) {
      Alert.alert('Invalid Phone Number', 'Please check the phone number.');
      return;
    }

    if (saving) return;
    setSaving(true);

    try {
      if (editingId === null) {
        if (contacts.length >= 5) {
          Alert.alert(
            'Contact Limit Reached',
            'RentSecure allows a maximum of five emergency contacts.'
          );
          return;
        }
        await api.createContact({ name: cleanName, phone: cleanPhone });
      } else {
        await api.updateContact(editingId, {
          name: cleanName,
          phone: cleanPhone,
        });
      }

      await loadContacts();
      clearForm();
      Alert.alert('Success', 'Contact saved and queued for device sync.');
    } catch (error) {
      console.error(error);
      Alert.alert(
        'Error',
        error instanceof Error ? error.message : 'Could not save the contact.'
      );
    } finally {
      setSaving(false);
    }
  }

  function startEditing(contact: Contact) {
    setEditingId(contact.id);
    setName(contact.name);
    setPhone(contact.phone);
  }

  function deleteContact(contact: Contact) {
    Alert.alert(
      'Delete Contact',
      `Are you sure you want to delete ${contact.name}?`,
      [
        { text: 'Cancel', style: 'cancel' },
        {
          text: 'Delete',
          style: 'destructive',
          onPress: async () => {
            try {
              await api.deleteContact(contact.id);
              if (editingId === contact.id) {
                clearForm();
              }
              await loadContacts();
            } catch (error) {
              console.error(error);
              Alert.alert(
                'Error',
                error instanceof Error
                  ? error.message
                  : 'Could not delete the contact.'
              );
            }
          },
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
        <Text style={styles.title}>Emergency Contacts</Text>
        <Text style={styles.subtitle}>
          Manage the trusted people notified by SMS during an alert.
        </Text>

        <View style={styles.infoCard}>
          <View style={styles.infoTopRow}>
            <Text style={styles.infoTitle}>
              {contacts.length} of 5 contacts saved
            </Text>
            <Ionicons
              name="people"
              size={18}
              color={colors.primarySoftText}
            />
          </View>
          <View style={styles.progressBackground}>
            <View
              style={[
                styles.progress,
                { width: `${(contacts.length / 5) * 100}%` },
              ]}
            />
          </View>
          <Text style={styles.infoText}>
            Contacts sync automatically to your RentSecure Pi for GSM SMS alerts.
          </Text>
        </View>

        <View style={styles.formCard}>
          <View style={styles.formHeader}>
            <Ionicons
              name={editingId !== null ? 'create-outline' : 'person-add-outline'}
              size={19}
              color={colors.primary}
            />
            <Text style={styles.formTitle}>
              {editingId !== null ? 'Edit Contact' : 'Add a Contact'}
            </Text>
          </View>

          <Text style={styles.label}>Full Name</Text>
          <TextInput
            style={styles.input}
            value={name}
            onChangeText={setName}
            placeholder="Enter contact name"
            placeholderTextColor={colors.placeholder}
            autoCapitalize="words"
            maxLength={80}
          />

          <Text style={styles.label}>Phone Number</Text>
          <TextInput
            style={styles.input}
            value={phone}
            onChangeText={setPhone}
            placeholder="+63 9XX XXX XXXX"
            placeholderTextColor={colors.placeholder}
            keyboardType="phone-pad"
            maxLength={20}
          />

          <Pressable
            style={[styles.primaryButton, saving && styles.disabledButton]}
            onPress={saveContact}
            disabled={loading || saving}
          >
            <Text style={styles.primaryButtonText}>
              {loading
                ? 'Loading…'
                : saving
                  ? 'Saving…'
                  : editingId !== null
                    ? 'Update Contact'
                    : 'Save Contact'}
            </Text>
          </Pressable>

          {editingId !== null && (
            <Pressable style={styles.cancelButton} onPress={clearForm}>
              <Text style={styles.cancelText}>Cancel Editing</Text>
            </Pressable>
          )}
        </View>

        <Text style={styles.sectionTitle}>Saved Contacts</Text>
        <View style={styles.searchWrap}>
          <Ionicons name="search-outline" size={17} color={colors.muted} />
          <TextInput
            style={styles.searchInput}
            value={search}
            onChangeText={setSearch}
            placeholder="Search by name or phone number"
            placeholderTextColor={colors.placeholder}
            autoCapitalize="none"
            accessibilityLabel="Search contacts by name or phone number"
          />
        </View>

        {!loading && contacts.length === 0 && (
          <View style={styles.emptyCard}>
            <Ionicons
              name="people-outline"
              size={32}
              color={colors.primary}
              style={{ marginBottom: 8 }}
            />
            <Text style={styles.emptyTitle}>No contacts yet</Text>
            <Text style={styles.emptyText}>
              Add your first trusted emergency contact above.
            </Text>
          </View>
        )}

        {!loading && contacts.length > 0 && visibleContacts.length === 0 && (
          <View style={styles.emptyCard}>
            <Text style={styles.emptyTitle}>No matching contacts</Text>
            <Text style={styles.emptyText}>
              Try a different name or phone number.
            </Text>
          </View>
        )}

        {visibleContacts.map((contact) => (
          <View key={contact.id} style={styles.contactCard}>
            <View style={styles.avatar}>
              <Text style={styles.avatarText}>
                {contact.name.charAt(0).toUpperCase()}
              </Text>
            </View>

            <View style={styles.contactDetails}>
              <Text style={styles.contactName}>{contact.name}</Text>
              <Text style={styles.contactPhone}>{contact.phone}</Text>
            </View>

            <View style={styles.actions}>
              <Pressable
                style={styles.iconActionBtn}
                onPress={() => startEditing(contact)}
                accessibilityLabel={`Edit ${contact.name}`}
              >
                <Ionicons name="create-outline" size={18} color={colors.primary} />
              </Pressable>

              <Pressable
                style={styles.iconActionBtn}
                onPress={() => deleteContact(contact)}
                accessibilityLabel={`Delete ${contact.name}`}
              >
                <Ionicons name="trash-outline" size={18} color={colors.danger} />
              </Pressable>
            </View>
          </View>
        ))}

        <View style={styles.noteCard}>
          <View style={styles.noteHeader}>
            <Ionicons
              name="chatbox-ellipses-outline"
              size={17}
              color={colors.warningText}
            />
            <Text style={styles.noteTitle}>GSM SMS Escalation</Text>
          </View>
          <Text style={styles.noteText}>
            Your first contact is notified immediately when an alert triggers.
            Remaining contacts are escalated automatically if not acknowledged
            within your timeout in Settings.
          </Text>
        </View>

        <Text style={styles.footer}>RentSecure • Portable renter security</Text>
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
      paddingTop: 56,
      paddingBottom: 40,
    },
    title: {
      color: c.brand,
      fontSize: 30,
      fontWeight: '800',
      letterSpacing: -0.4,
    },
    subtitle: {
      color: c.muted,
      fontSize: 13,
      lineHeight: 20,
      marginTop: 6,
      marginBottom: 20,
    },
    infoCard: {
      backgroundColor: c.primarySoft,
      borderRadius: 17,
      padding: 16,
      marginBottom: 20,
    },
    infoTopRow: {
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
      marginBottom: 10,
    },
    infoTitle: {
      color: c.primarySoftText,
      fontSize: 15,
      fontWeight: '800',
    },
    progressBackground: {
      height: 6,
      borderRadius: 4,
      backgroundColor: c.card,
      overflow: 'hidden',
      marginBottom: 10,
    },
    progress: {
      height: 6,
      borderRadius: 4,
      backgroundColor: c.primary,
    },
    infoText: {
      color: c.primarySoftText,
      fontSize: 12,
      lineHeight: 18,
      opacity: 0.9,
    },
    formCard: {
      backgroundColor: c.card,
      borderRadius: 18,
      padding: 18,
      borderWidth: 1,
      borderColor: c.border,
      marginBottom: 24,
    },
    formHeader: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 8,
      marginBottom: 16,
    },
    formTitle: {
      fontSize: 17,
      fontWeight: '800',
      color: c.text,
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
    primaryButton: {
      backgroundColor: c.primary,
      padding: 14,
      borderRadius: 12,
      alignItems: 'center',
      marginTop: 4,
    },
    disabledButton: {
      opacity: 0.6,
    },
    primaryButtonText: {
      color: '#FFFFFF',
      fontSize: 14,
      fontWeight: '800',
    },
    cancelButton: {
      padding: 12,
      alignItems: 'center',
      marginTop: 4,
    },
    cancelText: {
      color: c.muted,
      fontWeight: '700',
    },
    sectionTitle: {
      color: c.text,
      fontSize: 18,
      fontWeight: '800',
      marginBottom: 10,
    },
    searchWrap: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 9,
      backgroundColor: c.card,
      borderWidth: 1,
      borderColor: c.border,
      borderRadius: 12,
      paddingHorizontal: 13,
      marginBottom: 14,
    },
    searchInput: {
      flex: 1,
      paddingVertical: 11,
      fontSize: 14,
      color: c.text,
    },
    emptyCard: {
      backgroundColor: c.card,
      borderWidth: 1,
      borderColor: c.border,
      padding: 26,
      borderRadius: 16,
      alignItems: 'center',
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
    contactCard: {
      backgroundColor: c.card,
      borderRadius: 15,
      padding: 14,
      marginBottom: 10,
      flexDirection: 'row',
      alignItems: 'center',
      borderWidth: 1,
      borderColor: c.border,
    },
    avatar: {
      width: 42,
      height: 42,
      borderRadius: 14,
      backgroundColor: c.primarySoft,
      alignItems: 'center',
      justifyContent: 'center',
      marginRight: 12,
    },
    avatarText: {
      color: c.primarySoftText,
      fontSize: 17,
      fontWeight: '800',
    },
    contactDetails: {
      flex: 1,
    },
    contactName: {
      color: c.text,
      fontSize: 14,
      fontWeight: '800',
    },
    contactPhone: {
      color: c.muted,
      fontSize: 12,
      marginTop: 3,
    },
    actions: {
      flexDirection: 'row',
      gap: 6,
      marginLeft: 8,
    },
    iconActionBtn: {
      width: 36,
      height: 36,
      borderRadius: 10,
      backgroundColor: c.cardAlt,
      alignItems: 'center',
      justifyContent: 'center',
    },
    noteCard: {
      backgroundColor: c.warningSoft,
      borderRadius: 15,
      padding: 15,
      marginTop: 14,
    },
    noteHeader: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 7,
      marginBottom: 6,
    },
    noteTitle: {
      color: c.warningText,
      fontWeight: '800',
      fontSize: 13,
    },
    noteText: {
      color: c.warningSub,
      fontSize: 12,
      lineHeight: 19,
    },
    footer: {
      color: c.muted,
      fontSize: 11,
      textAlign: 'center',
      marginTop: 22,
    },
  });

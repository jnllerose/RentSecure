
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

export default function ContactsScreen() {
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
      Alert.alert('Success', 'Contact saved to the shared database.');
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
      >
        <Text style={styles.title}>Emergency Contacts</Text>
        <Text style={styles.subtitle}>
          Manage the trusted people who can be contacted during an emergency.
        </Text>

        <View style={styles.infoCard}>
          <Text style={styles.infoTitle}>
            {contacts.length} of 5 contacts saved
          </Text>
          <View style={styles.progressBackground}>
            <View
              style={[
                styles.progress,
                { width: `${(contacts.length / 5) * 100}%` },
              ]}
            />
          </View>
          <Text style={styles.infoText}>
            Contacts are shared with the security device backend.
          </Text>
        </View>

        <View style={styles.formCard}>
          <Text style={styles.formTitle}>
            {editingId !== null ? 'Edit Contact' : 'Add a Contact'}
          </Text>

          <Text style={styles.label}>Full Name</Text>
          <TextInput
            style={styles.input}
            value={name}
            onChangeText={setName}
            placeholder="Enter contact name"
            placeholderTextColor="#94A39B"
            autoCapitalize="words"
            maxLength={80}
          />

          <Text style={styles.label}>Phone Number</Text>
          <TextInput
            style={styles.input}
            value={phone}
            onChangeText={setPhone}
            placeholder="+63 9XX XXX XXXX"
            placeholderTextColor="#94A39B"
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
                ? 'Loading...'
                : saving
                  ? 'Saving...'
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
        <TextInput
          style={styles.input}
          value={search}
          onChangeText={setSearch}
          placeholder="Search by name or phone number"
          placeholderTextColor="#94A39B"
          autoCapitalize="none"
          accessibilityLabel="Search contacts by name or phone number"
        />

        {!loading && contacts.length === 0 && (
          <View style={styles.emptyCard}>
            <Text style={styles.emptyIcon}>♧</Text>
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
              <Pressable onPress={() => startEditing(contact)}>
                <Text style={styles.editText}>Edit</Text>
              </Pressable>

              <Pressable onPress={() => deleteContact(contact)}>
                <Text style={styles.deleteText}>Delete</Text>
              </Pressable>
            </View>
          </View>
        ))}

        <View style={styles.warningCard}>
          <Text style={styles.warningTitle}>Important</Text>
          <Text style={styles.warningText}>
            Contacts are stored centrally and available to the Raspberry Pi
            backend. GSM alert delivery still needs to be configured before
            contacts can receive RentSecure alerts.
          </Text>
        </View>

        <Text style={styles.footer}>
          RentSecure • Portable renter security
        </Text>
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
  backButton: {
    marginBottom: 22,
    alignSelf: 'flex-start',
    paddingVertical: 6,
  },
  backText: {
    color: '#287252',
    fontSize: 15,
    fontWeight: '700',
  },
  eyebrow: {
    color: '#287252',
    fontSize: 11,
    fontWeight: '800',
    letterSpacing: 2,
    marginBottom: 8,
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
    backgroundColor: '#DDEFE6',
    borderRadius: 16,
    padding: 17,
    marginBottom: 20,
  },
  infoTitle: {
    color: '#245B45',
    fontSize: 16,
    fontWeight: '800',
    marginBottom: 12,
  },
  progressBackground: {
    height: 6,
    borderRadius: 4,
    backgroundColor: '#C2DFCE',
    overflow: 'hidden',
    marginBottom: 10,
  },
  progress: {
    height: 6,
    borderRadius: 4,
    backgroundColor: '#287252',
  },
  infoText: {
    color: '#496B5B',
    fontSize: 12,
    lineHeight: 19,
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
  primaryButton: {
    backgroundColor: '#203F35',
    padding: 15,
    borderRadius: 12,
    alignItems: 'center',
    marginTop: 3,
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
    marginTop: 5,
  },
  cancelText: {
    color: '#64736D',
    fontWeight: '700',
  },
  sectionTitle: {
    color: '#20392F',
    fontSize: 19,
    fontWeight: '800',
    marginBottom: 12,
  },
  emptyCard: {
    backgroundColor: '#FFFFFF',
    padding: 24,
    borderRadius: 16,
    alignItems: 'center',
  },
  emptyIcon: {
    fontSize: 30,
    color: '#287252',
    marginBottom: 8,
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
  contactCard: {
    backgroundColor: '#FFFFFF',
    borderRadius: 15,
    padding: 14,
    marginBottom: 11,
    flexDirection: 'row',
    alignItems: 'center',
    borderWidth: 1,
    borderColor: '#E5EBE7',
  },
  avatar: {
    width: 42,
    height: 42,
    borderRadius: 14,
    backgroundColor: '#DDEFE6',
    alignItems: 'center',
    justifyContent: 'center',
    marginRight: 11,
  },
  avatarText: {
    color: '#245B45',
    fontSize: 17,
    fontWeight: '800',
  },
  contactDetails: {
    flex: 1,
  },
  contactName: {
    color: '#20392F',
    fontSize: 14,
    fontWeight: '800',
  },
  contactPhone: {
    color: '#64736D',
    fontSize: 12,
    marginTop: 4,
  },
  actions: {
    gap: 12,
    alignItems: 'flex-end',
    marginLeft: 6,
  },
  editText: {
    color: '#287252',
    fontSize: 12,
    fontWeight: '800',
  },
  deleteText: {
    color: '#C24141',
    fontSize: 12,
    fontWeight: '700',
  },
  warningCard: {
    backgroundColor: '#FFF3D8',
    borderRadius: 14,
    padding: 15,
    marginTop: 18,
  },
  warningTitle: {
    color: '#93681D',
    fontWeight: '800',
    marginBottom: 6,
  },
  warningText: {
    color: '#795F32',
    fontSize: 12,
    lineHeight: 19,
  },
  footer: {
    color: '#87948D',
    fontSize: 11,
    lineHeight: 17,
    textAlign: 'center',
    marginTop: 24,
  },
});

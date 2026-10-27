
import * as SQLite from 'expo-sqlite';
import { useEffect, useState } from 'react';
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

type Contact = {
  id: number;
  name: string;
  phone: string;
};

const dbPromise = SQLite.openDatabaseAsync('rentsecure.db');

export default function ContactsScreen() {
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [name, setName] = useState('');
  const [phone, setPhone] = useState('');
  const [editingId, setEditingId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    initializeDatabase();
  }, []);

  async function initializeDatabase() {
    try {
      const db = await dbPromise;

      await db.execAsync(`
        CREATE TABLE IF NOT EXISTS emergency_contacts (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          name TEXT NOT NULL,
          phone TEXT NOT NULL
        );
      `);

      await loadContacts();
    } catch (error) {
      console.error(error);
      Alert.alert('Database Error', 'Could not load emergency contacts.');
    } finally {
      setLoading(false);
    }
  }

  async function loadContacts() {
    const db = await dbPromise;

    const rows = await db.getAllAsync<Contact>(
      'SELECT id, name, phone FROM emergency_contacts ORDER BY id ASC'
    );

    setContacts(rows);
  }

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
      const db = await dbPromise;

      if (editingId === null) {
        if (contacts.length >= 5) {
          Alert.alert(
            'Contact Limit Reached',
            'RentSecure allows a maximum of five emergency contacts.'
          );
          return;
        }

        await db.runAsync(
          'INSERT INTO emergency_contacts (name, phone) VALUES (?, ?)',
          cleanName,
          cleanPhone
        );
      } else {
        await db.runAsync(
          'UPDATE emergency_contacts SET name = ?, phone = ? WHERE id = ?',
          cleanName,
          cleanPhone,
          editingId
        );
      }

      await loadContacts();
      clearForm();
      Alert.alert('Success', 'Contact saved on this phone.');
    } catch (error) {
      console.error(error);
      Alert.alert('Error', 'Could not save the contact.');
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
              const db = await dbPromise;

              await db.runAsync(
                'DELETE FROM emergency_contacts WHERE id = ?',
                contact.id
              );

              if (editingId === contact.id) {
                clearForm();
              }

              await loadContacts();
            } catch (error) {
              console.error(error);
              Alert.alert('Error', 'Could not delete the contact.');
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
            Contacts are currently stored locally on this phone.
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

        {!loading && contacts.length === 0 && (
          <View style={styles.emptyCard}>
            <Text style={styles.emptyIcon}>♧</Text>
            <Text style={styles.emptyTitle}>No contacts yet</Text>
            <Text style={styles.emptyText}>
              Add your first trusted emergency contact above.
            </Text>
          </View>
        )}

        {contacts.map((contact, index) => (
          <View key={contact.id} style={styles.contactCard}>
            <View style={styles.avatar}>
              <Text style={styles.avatarText}>
                {contact.name.charAt(0).toUpperCase()}
              </Text>
            </View>

            <View style={styles.contactDetails}>
              <Text style={styles.contactName}>{contact.name}</Text>
              <Text style={styles.contactPhone}>{contact.phone}</Text>
              <Text style={styles.contactNumber}>
                Emergency Contact {index + 1}
              </Text>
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
            Saving contacts here does not send them to the Orange Pi device.
            Backend synchronization and GSM alert configuration are still
            needed before these contacts can receive RentSecure alerts.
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
  contactNumber: {
    color: '#287252',
    fontSize: 10,
    marginTop: 5,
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

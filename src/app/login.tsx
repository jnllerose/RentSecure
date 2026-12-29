import { Ionicons } from '@expo/vector-icons';
import { Redirect } from 'expo-router';
import { useMemo, useState } from 'react';
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';

import { api } from '@/lib/api';
import { useAuth } from '@/lib/auth-context';
import { useAppTheme, type AppColors } from '@/lib/theme-context';

export default function LoginScreen() {
  const { token, signIn } = useAuth();
  const { colors, isDark, toggleTheme } = useAppTheme();
  const styles = useMemo(() => createStyles(colors), [colors]);

  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [fullName, setFullName] = useState('');
  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (token) return <Redirect href="/" />;

  async function submit() {
    if (busy) return;
    setError(null);

    const digits = phone.replace(/\D/g, '');
    if (digits.length < 7 || digits.length > 15) {
      setError('Enter a valid phone number (7–15 digits).');
      return;
    }
    if (mode === 'register' && password.length < 8) {
      setError('Password must be at least 8 characters.');
      return;
    }

    setBusy(true);
    try {
      const result =
        mode === 'login'
          ? await api.login(phone.trim(), password)
          : await api.register(fullName.trim(), phone.trim(), password);
      signIn(result.access_token, result.refresh_token);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Something went wrong.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <KeyboardAvoidingView
      style={styles.container}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}
    >
      <Pressable
        style={styles.themeCornerBtn}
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

      <View style={styles.card}>
        <View style={styles.emblem}>
          <Ionicons name="shield-checkmark" size={28} color={colors.primary} />
        </View>

        <Text style={styles.brand}>RentSecure</Text>
        <Text style={styles.subtitle}>
          {mode === 'login'
            ? 'Sign in to protect your rental space'
            : 'Create your RentSecure account'}
        </Text>

        {mode === 'register' && (
          <>
            <Text style={styles.label}>Full name</Text>
            <TextInput
              style={styles.input}
              value={fullName}
              onChangeText={setFullName}
              placeholder="Juan Dela Cruz"
              placeholderTextColor={colors.placeholder}
              autoCapitalize="words"
            />
          </>
        )}

        <Text style={styles.label}>Phone number</Text>
        <TextInput
          style={styles.input}
          value={phone}
          onChangeText={setPhone}
          placeholder="09XXXXXXXXX"
          placeholderTextColor={colors.placeholder}
          keyboardType="phone-pad"
          autoCapitalize="none"
        />

        <Text style={styles.label}>Password</Text>
        <TextInput
          style={styles.input}
          value={password}
          onChangeText={setPassword}
          placeholder={mode === 'register' ? '8+ characters' : 'Your password'}
          placeholderTextColor={colors.placeholder}
          secureTextEntry
        />

        {error !== null && (
          <View style={styles.errorBox}>
            <Ionicons
              name="alert-circle-outline"
              size={15}
              color={colors.danger}
            />
            <Text style={styles.error}>{error}</Text>
          </View>
        )}

        <Pressable
          style={[styles.button, busy && styles.disabled]}
          onPress={submit}
          disabled={busy}
        >
          {busy ? (
            <ActivityIndicator color="#FFFFFF" />
          ) : (
            <Text style={styles.buttonText}>
              {mode === 'login' ? 'Sign In' : 'Create Account'}
            </Text>
          )}
        </Pressable>

        <Pressable
          onPress={() => {
            setMode(mode === 'login' ? 'register' : 'login');
            setError(null);
          }}
        >
          <Text style={styles.switchText}>
            {mode === 'login'
              ? "Don't have an account? Register"
              : 'Already have an account? Sign in'}
          </Text>
        </Pressable>
      </View>
    </KeyboardAvoidingView>
  );
}

const createStyles = (c: AppColors) =>
  StyleSheet.create({
    container: {
      flex: 1,
      backgroundColor: c.bg,
      justifyContent: 'center',
      padding: 20,
    },
    themeCornerBtn: {
      position: 'absolute',
      top: 52,
      right: 20,
      width: 44,
      height: 44,
      borderRadius: 14,
      backgroundColor: c.card,
      borderWidth: 1,
      borderColor: c.border,
      alignItems: 'center',
      justifyContent: 'center',
    },
    card: {
      backgroundColor: c.card,
      borderRadius: 22,
      padding: 24,
      borderWidth: 1,
      borderColor: c.border,
    },
    emblem: {
      width: 54,
      height: 54,
      borderRadius: 16,
      backgroundColor: c.primarySoft,
      alignItems: 'center',
      justifyContent: 'center',
      alignSelf: 'center',
      marginBottom: 14,
    },
    brand: {
      fontSize: 28,
      fontWeight: '800',
      color: c.brand,
      textAlign: 'center',
      letterSpacing: -0.3,
    },
    subtitle: {
      color: c.muted,
      fontSize: 13,
      textAlign: 'center',
      marginTop: 5,
      marginBottom: 20,
    },
    label: {
      fontSize: 13,
      fontWeight: '700',
      color: c.textSecondary,
      marginBottom: 6,
      marginTop: 12,
    },
    input: {
      backgroundColor: c.inputBg,
      borderWidth: 1,
      borderColor: c.inputBorder,
      borderRadius: 11,
      paddingHorizontal: 13,
      paddingVertical: 12,
      fontSize: 15,
      color: c.text,
    },
    errorBox: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 7,
      backgroundColor: c.dangerSoft,
      borderWidth: 1,
      borderColor: c.dangerBorder,
      borderRadius: 10,
      padding: 10,
      marginTop: 14,
    },
    error: {
      flex: 1,
      color: c.danger,
      fontSize: 12,
      lineHeight: 17,
      fontWeight: '600',
    },
    button: {
      backgroundColor: c.primary,
      padding: 15,
      borderRadius: 12,
      alignItems: 'center',
      marginTop: 20,
    },
    disabled: {
      opacity: 0.6,
    },
    buttonText: {
      color: '#FFFFFF',
      fontSize: 15,
      fontWeight: '800',
    },
    switchText: {
      color: c.primary,
      fontSize: 13,
      fontWeight: '700',
      textAlign: 'center',
      marginTop: 18,
    },
  });

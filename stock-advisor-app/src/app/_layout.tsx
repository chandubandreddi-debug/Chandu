import { Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { Pressable, ScrollView, Text, View } from 'react-native';
import { SafeAreaProvider, SafeAreaView } from 'react-native-safe-area-context';
import { DISCLAIMER } from '../lib/legal';
import { useDisclaimer } from '../lib/storage';
import { useTheme } from '../lib/theme';

function DisclaimerGate({ children }: { children: React.ReactNode }) {
  const t = useTheme();
  const { accepted, accept, loaded } = useDisclaimer();
  if (!loaded) return <View style={{ flex: 1, backgroundColor: t.bg }} />;
  if (accepted) return <>{children}</>;
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: t.bg }}>
      <ScrollView contentContainerStyle={{ padding: 24 }}>
        <Text style={{ fontSize: 30, fontWeight: '800', color: t.text, marginTop: 20 }}>StockSense NSE</Text>
        <Text style={{ color: t.sub, fontSize: 15, marginTop: 6, marginBottom: 24 }}>
          Live NSE data, worldwide news and transparent analysis for every horizon.
        </Text>
        <Text style={{ color: t.text, fontSize: 17, fontWeight: '700', marginBottom: 10 }}>Before you start</Text>
        {DISCLAIMER.map((p, i) => (
          <Text key={i} style={{ color: t.sub, fontSize: 14, lineHeight: 21, marginBottom: 10 }}>
            {p}
          </Text>
        ))}
        <Pressable
          onPress={accept}
          style={{ backgroundColor: t.accent, padding: 16, borderRadius: 14, alignItems: 'center', marginTop: 16 }}
          accessibilityRole="button"
        >
          <Text style={{ color: '#fff', fontSize: 16, fontWeight: '700' }}>I understand — continue</Text>
        </Pressable>
      </ScrollView>
    </SafeAreaView>
  );
}

export default function RootLayout() {
  const t = useTheme();
  return (
    <SafeAreaProvider>
      <StatusBar style={t.dark ? 'light' : 'dark'} />
      <DisclaimerGate>
        <Stack
          screenOptions={{
            headerStyle: { backgroundColor: t.bg },
            headerTintColor: t.text,
            headerShadowVisible: false,
            contentStyle: { backgroundColor: t.bg },
            headerTitleStyle: { fontWeight: '700' },
          }}
        >
          <Stack.Screen name="index" options={{ headerShown: false }} />
          <Stack.Screen name="stock/[symbol]" options={{ title: '' }} />
          <Stack.Screen name="settings" options={{ title: 'Settings & About' }} />
        </Stack>
      </DisclaimerGate>
    </SafeAreaProvider>
  );
}

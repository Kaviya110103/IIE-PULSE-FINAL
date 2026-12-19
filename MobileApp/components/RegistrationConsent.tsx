import { useState } from 'react';
import { Modal, Pressable, ScrollView, Text, View, SafeAreaView, useColorScheme } from 'react-native';
import legal from '@/constants/legal.json';

export default function RegistrationConsent({ accepted, disabled, onChange }: { accepted: boolean; disabled?: boolean; onChange: (value: boolean) => void }) {
  const [page, setPage] = useState<'privacy' | 'terms' | null>(null);
  const titles = { privacy: 'Privacy Policy', terms: 'Terms & Conditions' };
  const dark = useColorScheme() === 'dark';
  const color = dark ? '#ffffff' : '#171827';
  const linkColor = dark ? '#c7a8ff' : '#5523d2';

  return <View style={{ width: '100%', gap: 12, paddingVertical: 16 }}>
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10, padding: 12, backgroundColor: dark ? '#272434' : '#f4f3f8', borderRadius: 6 }}>
      <Pressable accessibilityRole="checkbox" accessibilityLabel="I agree to the Privacy Policy and Terms & Conditions" accessibilityState={{ checked: accepted, disabled }} disabled={disabled} hitSlop={8} onPress={() => onChange(!accepted)}>
        <Text style={{ fontSize: 24, color: accepted ? '#226844' : '#68736d' }}>{accepted ? '\u2611' : '\u2610'}</Text>
      </Pressable>
      <View style={{ flex: 1, flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center' }}>
        <Text style={{ color, fontSize: 15 }}>I agree to the </Text>
        <Pressable accessibilityRole="link" onPress={() => setPage('privacy')}><Text style={{ color: linkColor, fontSize: 15, textDecorationLine: 'underline' }}>Privacy Policy</Text></Pressable>
        <Text style={{ color, fontSize: 15 }}> and </Text>
        <Pressable accessibilityRole="link" onPress={() => setPage('terms')}><Text style={{ color: linkColor, fontSize: 15, textDecorationLine: 'underline' }}>Terms & Conditions</Text></Pressable>
      </View>
    </View>
    <Modal visible={page !== null} animationType="slide" onRequestClose={() => setPage(null)}>
      <SafeAreaView style={{ flex: 1, backgroundColor: '#fff' }}>
        <View style={{ padding: 20, borderBottomWidth: 1, borderColor: '#ddd', gap: 12 }}><Pressable onPress={() => setPage(null)}><Text style={{ color: '#175eaa' }}>Back</Text></Pressable><Text style={{ fontSize: 22, fontWeight: '700' }}>{page && titles[page]}</Text></View>
        <ScrollView contentContainerStyle={{ padding: 24 }}>
          <View style={{ width: '100%', maxWidth: 780, alignSelf: 'center' }}>
            {page && legal[page].map((text, i) => <Text key={i} style={{ color: '#35433e', fontSize: i === 0 ? 24 : /^\d+\./.test(text) ? 19 : 16, lineHeight: 28, marginTop: /^\d+\./.test(text) ? 22 : 0, marginBottom: 14, fontWeight: i === 0 || /^\d+\./.test(text) ? '700' : '400' }}>{text}</Text>)}
          </View>
        </ScrollView>
      </SafeAreaView>
    </Modal>
  </View>;
}

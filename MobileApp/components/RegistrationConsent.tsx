import { useState } from 'react';
import { Modal, Pressable, ScrollView, Text, View, SafeAreaView, useColorScheme } from 'react-native';
import legal from '@/constants/legal.json';

export default function RegistrationConsent({ onChange }: { onChange: (value: boolean) => void }) {
  const [page, setPage] = useState<'privacy' | 'terms' | null>(null);
  const [accepted, setAccepted] = useState({ privacy: false, terms: false });
  const [read, setRead] = useState(false);
  const titles = { privacy: 'Privacy Policy', terms: 'Terms & Conditions' };
  const dark = useColorScheme() === 'dark';
  return <View style={{ width: '100%', alignSelf: 'stretch', gap: 12, paddingVertical: 16 }}>
    {(['privacy', 'terms'] as const).map(key => <View key={key} style={{ width: '100%', flexDirection: 'row', alignItems: 'center', gap: 12, minHeight: 52, paddingHorizontal: 12, backgroundColor: dark ? '#272434' : '#f4f3f8', borderRadius: 6 }}>
      <Pressable accessibilityRole="checkbox" accessibilityLabel={`Accept ${titles[key]}`} accessibilityState={{ checked: accepted[key] }} hitSlop={8} onPress={() => {
        if (accepted[key]) { setAccepted(prev => ({ ...prev, [key]: false })); onChange(false); }
        else { setRead(false); setPage(key); }
      }}><Text style={{ fontSize: 24, color: accepted[key] ? '#226844' : '#68736d' }}>{accepted[key] ? '\u2611' : '\u2610'}</Text></Pressable>
      <Pressable accessibilityRole="link" onPress={() => { setRead(false); setPage(key); }} style={{ flex: 1, minWidth: 0, paddingVertical: 12 }}><Text style={{ color: dark ? '#ffffff' : '#171827', fontSize: 15, fontWeight: '600', flexShrink: 1 }}>I agree to the <Text style={{ color: dark ? '#c7a8ff' : '#5523d2', textDecorationLine: 'underline' }}>{titles[key]}</Text></Text></Pressable>
    </View>)}
    <Modal visible={page !== null} animationType="slide" onRequestClose={() => setPage(null)}>
      <SafeAreaView style={{ flex: 1, backgroundColor: '#fff' }}>
        <View style={{ padding: 20, borderBottomWidth: 1, borderColor: '#ddd', gap: 12 }}><Pressable onPress={() => setPage(null)}><Text style={{ color: '#175eaa' }}>Back</Text></Pressable><Text style={{ fontSize: 22, fontWeight: '700' }}>{page && titles[page]}</Text></View>
        <ScrollView contentContainerStyle={{ padding: 24 }} scrollEventThrottle={100} onScroll={({ nativeEvent: e }) => { if (e.contentOffset.y + e.layoutMeasurement.height >= e.contentSize.height - 100) setRead(true); }}>
          <View style={{ width: '100%', maxWidth: 780, alignSelf: 'center' }}>
          {page && legal[page].map((text, i) => <Text key={i} style={{ color: '#35433e', textAlign: 'left', fontSize: i === 0 ? 24 : /^\d+\./.test(text) ? 19 : 16, lineHeight: 28, marginTop: /^\d+\./.test(text) ? 22 : 0, marginBottom: 14, fontWeight: i === 0 || /^\d+\./.test(text) ? '700' : '400', ...(i === 1 ? { backgroundColor: '#f3f6f5', padding: 16, fontSize: 14, borderLeftWidth: 3, borderLeftColor: '#226844' } : {}) }}>{text}</Text>)}
          <View style={{ marginTop: 24, paddingTop: 24, borderTopWidth: 1, borderColor: '#e2e7e5', alignItems: 'center' }}>
            <Pressable accessibilityRole="button" disabled={!read} style={{ paddingVertical: 14, paddingHorizontal: 28, marginBottom: 16, backgroundColor: read ? '#226844' : '#777', borderRadius: 6 }} onPress={() => { if (page) { const next = { ...accepted, [page]: true }; setAccepted(next); onChange(next.privacy && next.terms); } setPage(null); }}><Text style={{ color: '#fff', fontSize: 16, textAlign: 'center', fontWeight: '700' }}>Read and Accept</Text></Pressable>
          </View>
          </View>
        </ScrollView>
      </SafeAreaView>
    </Modal>
  </View>;
}

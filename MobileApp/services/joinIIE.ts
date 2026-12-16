import AsyncStorage from '@react-native-async-storage/async-storage';
import { Alert } from 'react-native';
import api from './api';

export function showJoinIIEPrompt() {
  Alert.alert(
    'Join IIE',
    'Would you like our counselor to call you about joining IIE?',
    [
      { text: 'Cancel', style: 'cancel' },
      {
        text: 'Call Me',
        onPress: async () => {
          try {
            const guest = JSON.parse(await AsyncStorage.getItem('guest_session') || 'null');
            if (!guest?.public_session) throw new Error('Please sign in and try again.');
            await api.post('/public-users/request-callback/', { public_session: guest.public_session });
            Alert.alert('Request received', 'Our counselor will call you soon.');
          } catch (error: any) {
            Alert.alert('Could not request a call', error?.response?.data?.error || error?.message || 'Please try again.');
          }
        },
      },
    ],
  );
}

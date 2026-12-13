import { getAnalytics, isSupported } from 'firebase/analytics';
import { initializeApp } from 'firebase/app';
import { connectAuthEmulator, getAuth } from 'firebase/auth';

const useEmulator = import.meta.env.VITE_FIREBASE_USE_EMULATOR === 'true';

const firebaseConfig = {
  apiKey: import.meta.env.VITE_FIREBASE_API_KEY || 'AIzaSyA-FQu1AQPJNfmjPKokpn-mjBVIoOHaGdw',
  authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN || 'volt-1a2a0.firebaseapp.com',
  databaseURL:
    import.meta.env.VITE_FIREBASE_DATABASE_URL ||
    'https://volt-1a2a0-default-rtdb.asia-southeast1.firebasedatabase.app',
  projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID || 'volt-1a2a0',
  storageBucket: import.meta.env.VITE_FIREBASE_STORAGE_BUCKET || 'volt-1a2a0.firebasestorage.app',
  messagingSenderId: import.meta.env.VITE_FIREBASE_MESSAGING_SENDER_ID || '973651475709',
  appId: import.meta.env.VITE_FIREBASE_APP_ID || '1:973651475709:web:409059fa39bd3800279294',
  measurementId: import.meta.env.VITE_FIREBASE_MEASUREMENT_ID || 'G-50YNRC6G4E',
};

const app = initializeApp(firebaseConfig);
export const firebaseAuth = getAuth(app);

if (useEmulator) {
  const emulatorUrl = import.meta.env.VITE_FIREBASE_AUTH_EMULATOR_URL || 'http://localhost:9099';
  connectAuthEmulator(firebaseAuth, emulatorUrl, { disableWarnings: true });
} else if (typeof window !== 'undefined') {
  void isSupported().then((supported) => {
    if (supported) {
      getAnalytics(app);
    }
  });
}

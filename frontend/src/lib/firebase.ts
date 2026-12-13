import { initializeApp } from 'firebase/app';
import { connectAuthEmulator, getAuth } from 'firebase/auth';

const firebaseConfig = {
  apiKey: import.meta.env.VITE_FIREBASE_API_KEY ?? 'demo-emulator-api-key',
  authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN ?? 'voltiq-local.firebaseapp.com',
  projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID ?? 'voltiq-local',
};

const app = initializeApp(firebaseConfig);
export const firebaseAuth = getAuth(app);

const useEmulator = (import.meta.env.VITE_FIREBASE_USE_EMULATOR ?? 'true') === 'true';
const emulatorUrl = import.meta.env.VITE_FIREBASE_AUTH_EMULATOR_URL ?? 'http://localhost:9099';

if (useEmulator) {
  connectAuthEmulator(firebaseAuth, emulatorUrl, { disableWarnings: true });
}

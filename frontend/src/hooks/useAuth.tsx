import {
  createUserWithEmailAndPassword,
  onIdTokenChanged,
  signInWithEmailAndPassword,
  signOut,
  type User,
} from 'firebase/auth';
import {
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from 'react';
import { api, type AuthMePayload } from '../api/client.ts';
import { firebaseAuth } from '../lib/firebase.ts';
import { AuthContext, type AuthContextValue } from './authContext.ts';

export function AuthProvider({ children }: { children: ReactNode }) {
  const [firebaseUser, setFirebaseUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [profile, setProfile] = useState<AuthMePayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [authError, setAuthError] = useState<string | null>(null);

  const syncUser = useCallback(async (user: User | null, forceRefresh = false) => {
    if (!user) {
      setToken(null);
      setProfile(null);
      setAuthError(null);
      setLoading(false);
      return;
    }
    try {
      const idToken = await user.getIdToken(forceRefresh);
      setToken(idToken);
      const me = await api.getMe(idToken);
      setProfile(me);
      setAuthError(null);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : 'Failed to verify session');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const unsub = onIdTokenChanged(firebaseAuth, (user) => {
      setFirebaseUser(user);
      void syncUser(user, false);
    });
    return unsub;
  }, [syncUser]);

  const signIn = useCallback(async (email: string, password: string) => {
    setLoading(true);
    setAuthError(null);
    const cred = await signInWithEmailAndPassword(firebaseAuth, email, password);
    await syncUser(cred.user, true);
  }, [syncUser]);

  const register = useCallback(async (email: string, password: string) => {
    setLoading(true);
    setAuthError(null);
    const cred = await createUserWithEmailAndPassword(firebaseAuth, email, password);
    await syncUser(cred.user, true);
  }, [syncUser]);

  const refreshSession = useCallback(async () => {
    if (firebaseAuth.currentUser) {
      await syncUser(firebaseAuth.currentUser, true);
    }
  }, [syncUser]);

  const logout = useCallback(async () => {
    await signOut(firebaseAuth);
    setToken(null);
    setProfile(null);
  }, []);

  return (
    <AuthContext.Provider
      value={{
        firebaseUser,
        token,
        profile,
        loading,
        authError,
        signIn,
        register,
        refreshSession,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used inside AuthProvider');
  }
  return ctx;
}

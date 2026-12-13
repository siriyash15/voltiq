import { createContext } from 'react';
import type { User } from 'firebase/auth';
import type { AuthMePayload } from '../api/client.ts';

export interface AuthContextValue {
  firebaseUser: User | null;
  token: string | null;
  profile: AuthMePayload | null;
  loading: boolean;
  authError: string | null;
  signIn: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string) => Promise<void>;
  refreshSession: () => Promise<void>;
  logout: () => Promise<void>;
}

export const AuthContext = createContext<AuthContextValue | null>(null);

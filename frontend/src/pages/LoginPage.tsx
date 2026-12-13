import { useState, type SyntheticEvent } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { api } from '../api/client.ts';
import { useAuth } from '../hooks/useAuth.tsx';

export function LoginPage() {
  const navigate = useNavigate();
  const { firebaseUser, token, profile, loading, authError, signIn, register, refreshSession } =
    useAuth();

  const [mode, setMode] = useState<'signin' | 'register'>('signin');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [orgName, setOrgName] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  if (!loading && profile?.onboarded) {
    return <Navigate to="/dashboard" replace />;
  }

  const handleAuthSubmit = async (e: SyntheticEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setErrorMsg(null);
    try {
      if (mode === 'signin') {
        await signIn(email, password);
      } else {
        await register(email, password);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Authentication failed');
    } finally {
      setSubmitting(false);
    }
  };

  const handleOnboardSubmit = async (e: SyntheticEvent) => {
    e.preventDefault();
    if (!token) return;
    setSubmitting(true);
    setErrorMsg(null);
    try {
      await api.onboardOrg(token, { orgName, displayName });
      await refreshSession();
      void navigate('/dashboard');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Organization onboarding failed');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-bg px-4 text-slate-100">
      <div className="w-full max-w-md space-y-6 rounded-2xl border border-slate-800 bg-surface p-8">
        <div>
          <h1 className="text-2xl font-bold text-slate-50">VoltIQ Access</h1>
          <p className="mt-1 text-sm text-slate-400">
            Authenticated via Firebase Auth (Emulator in dev, identical ID token verification).
          </p>
        </div>

        {(errorMsg || authError) && (
          <div className="rounded-lg border border-rose-500/40 bg-rose-950/30 p-3 text-xs text-rose-200">
            {errorMsg ?? authError}
          </div>
        )}

        {firebaseUser && profile && !profile.onboarded ? (
          <form onSubmit={(e) => { void handleOnboardSubmit(e); }} className="space-y-4">
            <div className="rounded-lg border border-primary/30 bg-primary/10 p-3 text-xs text-slate-200">
              Signed in as <span className="font-mono">{profile.email ?? profile.uid}</span>. Create
              your organization to receive <code>orgId</code> and <code>admin</code> custom claims.
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-300">Organization Name</label>
              <input
                type="text"
                required
                minLength={2}
                value={orgName}
                onChange={(e) => { setOrgName(e.target.value); }}
                placeholder="Acme Campus EV Ops"
                className="mt-1 w-full rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm text-slate-100 focus:border-primary focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-300">Your Display Name</label>
              <input
                type="text"
                required
                minLength={1}
                value={displayName}
                onChange={(e) => { setDisplayName(e.target.value); }}
                placeholder="Facility Manager"
                className="mt-1 w-full rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm text-slate-100 focus:border-primary focus:outline-none"
              />
            </div>
            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded-lg bg-secondary py-2.5 text-sm font-semibold text-slate-950 hover:bg-secondary/90 disabled:opacity-50"
            >
              {submitting ? 'Provisioning Organization...' : 'Create Organization & Continue'}
            </button>
          </form>
        ) : (
          <>
            <div className="grid grid-cols-2 gap-2 rounded-lg bg-bg p-1">
              <button
                type="button"
                onClick={() => { setMode('signin'); }}
                className={`rounded-md py-1.5 text-xs font-semibold ${
                  mode === 'signin' ? 'bg-primary text-white' : 'text-slate-400'
                }`}
              >
                Sign In
              </button>
              <button
                type="button"
                onClick={() => { setMode('register'); }}
                className={`rounded-md py-1.5 text-xs font-semibold ${
                  mode === 'register' ? 'bg-primary text-white' : 'text-slate-400'
                }`}
              >
                Register
              </button>
            </div>

            <form onSubmit={(e) => { void handleAuthSubmit(e); }} className="space-y-4">
              <div>
                <label className="block text-xs font-medium text-slate-300">Work Email</label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => { setEmail(e.target.value); }}
                  placeholder="operator@company.com"
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm text-slate-100 focus:border-primary focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-300">Password</label>
                <input
                  type="password"
                  required
                  minLength={6}
                  value={password}
                  onChange={(e) => { setPassword(e.target.value); }}
                  placeholder="••••••••"
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm text-slate-100 focus:border-primary focus:outline-none"
                />
              </div>
              <button
                type="submit"
                disabled={submitting || loading}
                className="w-full rounded-lg bg-primary py-2.5 text-sm font-semibold text-white hover:bg-primary/90 disabled:opacity-50"
              >
                {submitting
                  ? 'Authenticating...'
                  : mode === 'signin'
                    ? 'Sign In'
                    : 'Create Account'}
              </button>
            </form>
          </>
        )}
      </div>
    </div>
  );
}

import { RefreshCw } from 'lucide-react';
import { PageHeader } from '../components/States.tsx';
import { useAuth } from '../hooks/useAuth.tsx';

export function ProfilePage() {
  const { profile, refreshSession } = useAuth();

  return (
    <div className="space-y-6">
      <PageHeader
        title="Profile & Verified Claims"
        subtitle="Identity and organization claims verified from your Firebase ID token."
        actions={
          <button
            type="button"
            onClick={() => { void refreshSession(); }}
            className="inline-flex items-center gap-2 rounded-lg border border-slate-700 px-3 py-2 text-xs font-medium hover:bg-slate-800"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh Token Claims
          </button>
        }
      />

      <div className="rounded-xl border border-slate-800 bg-surface p-6 space-y-5">
        <dl className="grid gap-4 sm:grid-cols-3 text-sm">
          <div>
            <dt className="text-slate-400">Workspace / Organization</dt>
            <dd className="mt-1 font-semibold text-primary">
              {profile?.orgName ?? 'Organization'}
            </dd>
          </div>
          <div>
            <dt className="text-slate-400">Email</dt>
            <dd className="mt-1 text-slate-100">{profile?.email ?? '—'}</dd>
          </div>
          <div>
            <dt className="text-slate-400">Access Role</dt>
            <dd className="mt-1 font-mono uppercase text-secondary">
              {profile?.role ?? 'None'}
            </dd>
          </div>
        </dl>

        <details className="rounded-lg border border-slate-800 bg-bg/50 px-4 py-3 text-xs">
          <summary className="cursor-pointer font-medium text-slate-400 hover:text-slate-200">
            Technical Token Claims (Firebase UID &amp; Org ID)
          </summary>
          <dl className="mt-3 grid gap-3 sm:grid-cols-2 font-mono text-slate-300">
            <div>
              <dt className="text-slate-500">Organization ID (orgId)</dt>
              <dd className="mt-0.5">{profile?.orgId ?? 'Unassigned'}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Firebase Auth UID</dt>
              <dd className="mt-0.5 break-all">{profile?.uid ?? '—'}</dd>
            </div>
          </dl>
        </details>
      </div>
    </div>
  );
}

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Save } from 'lucide-react';
import { useEffect, useState, type SyntheticEvent } from 'react';
import { api, type SiteSettingsUpdate } from '../api/client.ts';
import { ErrorState, LoadingState, PageHeader } from '../components/States.tsx';
import { useAuth } from '../hooks/useAuth.tsx';

export function SettingsPage() {
  const { token, profile } = useAuth();
  const queryClient = useQueryClient();

  const settingsQuery = useQuery({
    queryKey: ['settings', profile?.orgId],
    queryFn: () => api.getSettings(token ?? ''),
    enabled: Boolean(token && profile?.onboarded),
  });

  const [form, setForm] = useState<SiteSettingsUpdate | null>(null);

  useEffect(() => {
    if (settingsQuery.data && !form) {
      const s = settingsQuery.data;
      setForm({
        siteName: s.siteName,
        gridImportLimitKw: s.gridImportLimitKw,
        solarRatedKwp: s.solarRatedKwp,
        latitude: s.latitude,
        longitude: s.longitude,
        touPeriods: s.touPeriods,
        defaultWeights: s.defaultWeights,
      });
    }
  }, [settingsQuery.data, form]);

  const updateMutation = useMutation({
    mutationFn: (payload: SiteSettingsUpdate) => api.updateSettings(token ?? '', payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['settings'] });
    },
  });

  if (settingsQuery.isPending || !form) {
    return <LoadingState message="Loading site settings..." />;
  }
  if (settingsQuery.isError) return <ErrorState error={settingsQuery.error} />;

  const handleSubmit = (e: SyntheticEvent) => {
    e.preventDefault();
    updateMutation.mutate(form);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Site Settings"
        subtitle="Configure transformer grid import limit, PV array capacity, and objective weights."
      />

      <form
        onSubmit={handleSubmit}
        className="space-y-6 rounded-xl border border-slate-800 bg-surface p-6"
      >
        <div className="grid gap-4 sm:grid-cols-3">
          <label className="text-xs text-slate-300">
            Site Name
            <input
              required
              value={form.siteName}
              onChange={(e) => { setForm({ ...form, siteName: e.target.value }); }}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm"
            />
          </label>
          <label className="text-xs text-slate-300">
            Grid Import Limit (kW)
            <input
              type="number"
              min="5"
              step="1"
              value={form.gridImportLimitKw}
              onChange={(e) => {
                setForm({ ...form, gridImportLimitKw: Number(e.target.value) });
              }}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm"
            />
          </label>
          <label className="text-xs text-slate-300">
            Solar PV Capacity (kWp)
            <input
              type="number"
              min="0"
              step="1"
              value={form.solarRatedKwp}
              onChange={(e) => { setForm({ ...form, solarRatedKwp: Number(e.target.value) }); }}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm"
            />
          </label>
        </div>

        <div>
          <h3 className="text-sm font-semibold text-slate-200">Objective Weights</h3>
          <div className="mt-3 grid gap-3 sm:grid-cols-5">
            {(
              [
                ['waitingTime', 'Waiting Time'],
                ['energyCost', 'Energy Cost'],
                ['peakGridKw', 'Peak Grid kW'],
                ['renewableUtilization', 'Solar Utilization'],
                ['fairness', 'Fairness (Jain)'],
              ] as const
            ).map(([key, label]) => (
              <label key={key} className="text-xs text-slate-400">
                {label}
                <input
                  type="number"
                  min="0"
                  step="0.05"
                  value={form.defaultWeights[key]}
                  onChange={(e) => {
                    setForm({
                      ...form,
                      defaultWeights: {
                        ...form.defaultWeights,
                        [key]: Number(e.target.value),
                      },
                    });
                  }}
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm text-slate-100"
                />
              </label>
            ))}
          </div>
        </div>

        {updateMutation.isError && <ErrorState error={updateMutation.error} />}
        {updateMutation.isSuccess && (
          <div className="rounded-lg border border-secondary/40 bg-secondary/10 px-4 py-2 text-xs text-secondary">
            Site settings saved to Firestore.
          </div>
        )}

        <button
          type="submit"
          disabled={updateMutation.isPending}
          className="inline-flex items-center gap-2 rounded-lg bg-primary px-5 py-2 text-sm font-semibold text-white hover:bg-primary/90 disabled:opacity-50"
        >
          <Save className="h-4 w-4" />
          {updateMutation.isPending ? 'Saving...' : 'Save Settings'}
        </button>
      </form>
    </div>
  );
}

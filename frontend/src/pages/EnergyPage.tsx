import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { RefreshCw } from 'lucide-react';
import { useState } from 'react';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api } from '../api/client.ts';
import {
  DataSourceBadge,
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
} from '../components/States.tsx';
import { useAuth } from '../hooks/useAuth.tsx';

export function EnergyPage() {
  const { token, profile } = useAuth();
  const queryClient = useQueryClient();
  const [useSyntheticIfOffline, setUseSyntheticIfOffline] = useState(true);

  const forecastQuery = useQuery({
    queryKey: ['latestForecast', profile?.orgId],
    queryFn: () => api.getLatestForecast(token ?? ''),
    enabled: Boolean(token && profile?.onboarded),
    retry: false,
  });

  const generateMutation = useMutation({
    mutationFn: () =>
      api.generateForecast(token ?? '', {
        numSlots: 40,
        useSyntheticSolarIfOffline: useSyntheticIfOffline,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['latestForecast'] });
    },
  });

  const fc = forecastQuery.data;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Energy, Solar & Demand Forecast"
        subtitle="XGBoost short-term charging demand & peak forecast alongside Open-Meteo PV and ToU tariffs."
        badge={
          fc ? (
            <div className="flex flex-wrap gap-2">
              <DataSourceBadge source={fc.demandSource} customLabel={`DEMAND: ${fc.demandSource.toUpperCase()}`} />
              <DataSourceBadge source={fc.solarSource} customLabel={`SOLAR: ${fc.solarSource.toUpperCase()}`} />
              <DataSourceBadge source={fc.tariffSource} customLabel={`TARIFF: ${fc.tariffSource.toUpperCase()}`} />
            </div>
          ) : undefined
        }
        actions={
          <div className="flex items-center gap-3">
            <label className="flex items-center gap-1.5 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={useSyntheticIfOffline}
                onChange={(e) => { setUseSyntheticIfOffline(e.target.checked); }}
              />
              Allow labeled synthetic solar fallback
            </label>
            <button
              type="button"
              disabled={generateMutation.isPending}
              onClick={() => { generateMutation.mutate(); }}
              className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-white hover:bg-primary/90 disabled:opacity-50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              {generateMutation.isPending ? 'Generating...' : 'Generate Forecast'}
            </button>
          </div>
        }
      />

      {generateMutation.isError && <ErrorState error={generateMutation.error} />}
      {forecastQuery.isPending && <LoadingState message="Loading latest forecast..." />}

      {!fc && !forecastQuery.isPending && (
        <EmptyState
          title="No forecast generated yet"
          description="Click Generate Forecast above to evaluate the versioned XGBoost model, Open-Meteo solar PV curve, and site ToU tariff."
        />
      )}

      {fc && (
        <>
          <div className="grid gap-4 sm:grid-cols-3">
            <div className="rounded-xl border border-slate-800 bg-surface p-5">
              <div className="text-xs text-slate-400">Model Artifact Version</div>
              <div className="mt-1 font-mono text-lg font-bold">{fc.modelVersion}</div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-surface p-5">
              <div className="text-xs text-slate-400">XGBoost Demand MAE / RMSE</div>
              <div className="mt-1 font-mono text-lg font-bold text-secondary">
                {fc.demandMetrics
                  ? `${fc.demandMetrics.mae.toFixed(3)} / ${fc.demandMetrics.rmse.toFixed(3)} kW`
                  : 'N/A (Baseline)'}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-surface p-5">
              <div className="text-xs text-slate-400">Naive Persistence MAE / RMSE</div>
              <div className="mt-1 font-mono text-lg font-bold text-slate-200">
                {fc.baselineDemandMetrics
                  ? `${fc.baselineDemandMetrics.mae.toFixed(3)} / ${fc.baselineDemandMetrics.rmse.toFixed(3)} kW`
                  : 'N/A'}
              </div>
            </div>
          </div>

          <section className="rounded-xl border border-slate-800 bg-surface p-6 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-lg font-semibold">15-Minute Horizon Forecast</h2>
              <div className="flex gap-2">
                <DataSourceBadge source={fc.demandSource} />
                <DataSourceBadge source={fc.solarSource} />
              </div>
            </div>
            <div className="h-80 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={fc.slots}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
                  <XAxis dataKey="slotIndex" stroke="#94A3B8" fontSize={12} />
                  <YAxis stroke="#94A3B8" fontSize={12} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0F172A',
                      borderColor: '#334155',
                      color: '#F8FAFC',
                    }}
                  />
                  <Legend />
                  <Line
                    type="monotone"
                    dataKey="predictedDemandKw"
                    name="Predicted Demand (kW)"
                    stroke="#3B82F6"
                    strokeWidth={2}
                    dot={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="predictedPeakKw"
                    name="Predicted Peak (kW)"
                    stroke="#FACC15"
                    strokeWidth={2}
                    dot={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="solarKw"
                    name="Solar PV (kW)"
                    stroke="#22C55E"
                    strokeWidth={2}
                    dot={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </section>
        </>
      )}
    </div>
  );
}

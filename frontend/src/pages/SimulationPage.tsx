import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState, type SyntheticEvent } from 'react';
import { api, type SessionStatus } from '../api/client.ts';
import {
  DataSourceBadge,
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
} from '../components/States.tsx';
import { useAuth } from '../hooks/useAuth.tsx';

const NEXT_TRANSITIONS: Record<SessionStatus, SessionStatus[]> = {
  REQUESTED: ['AUTHORIZED', 'INTERRUPTED', 'FAULTED'],
  AUTHORIZED: ['CHARGING', 'INTERRUPTED', 'FAULTED'],
  CHARGING: ['COMPLETED', 'INTERRUPTED', 'FAULTED'],
  COMPLETED: [],
  INTERRUPTED: [],
  FAULTED: [],
};

export function SimulationPage() {
  const { token, profile } = useAuth();
  const queryClient = useQueryClient();

  const [vehicleId, setVehicleId] = useState('');
  const [stationId, setStationId] = useState('');
  const [targetKwh, setTargetKwh] = useState('15');

  const telQuery = useQuery({
    queryKey: ['telemetry', profile?.orgId],
    queryFn: () => api.listTelemetry(token ?? ''),
    enabled: Boolean(token && profile?.onboarded),
    refetchInterval: 5000,
  });

  const sessQuery = useQuery({
    queryKey: ['sessions', profile?.orgId],
    queryFn: () => api.listSessions(token ?? ''),
    enabled: Boolean(token && profile?.onboarded),
    refetchInterval: 5000,
  });

  const stationsQuery = useQuery({
    queryKey: ['stations', profile?.orgId],
    queryFn: () => api.listStations(token ?? ''),
    enabled: Boolean(token && profile?.onboarded),
  });

  const vehiclesQuery = useQuery({
    queryKey: ['vehicles', profile?.orgId],
    queryFn: () => api.listVehicles(token ?? ''),
    enabled: Boolean(token && profile?.onboarded),
  });

  const createSession = useMutation({
    mutationFn: () =>
      api.createSession(token ?? '', {
        vehicleId: vehicleId || (vehiclesQuery.data?.[0]?.vehicleId ?? ''),
        stationId: stationId || (stationsQuery.data?.[0]?.stationId ?? ''),
        targetEnergyKwh: Number(targetKwh),
        source: 'simulated',
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['sessions'] });
    },
  });

  const transition = useMutation({
    mutationFn: ({ id, target }: { id: string; target: SessionStatus }) =>
      api.transitionSession(token ?? '', id, { targetStatus: target }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['sessions'] });
    },
  });

  if (telQuery.isPending || sessQuery.isPending) {
    return <LoadingState message="Loading live telemetry and charging sessions..." />;
  }
  if (telQuery.isError) return <ErrorState error={telQuery.error} />;
  if (sessQuery.isError) return <ErrorState error={sessQuery.error} />;

  const latestSource = telQuery.data[0]?.source;
  const vehicleLabelById = new Map(
    (vehiclesQuery.data ?? []).map((v) => [v.vehicleId, v.label]),
  );

  const handleSessionCreate = (e: SyntheticEvent) => {
    e.preventDefault();
    createSession.mutate();
  };

  return (
    <div className="space-y-8">
      <PageHeader
        title="Simulation & Live Telemetry"
        subtitle="Real-time ESP32 telemetry ingestion stream and explicit charging session state machine."
        badge={<DataSourceBadge source={latestSource} />}
      />

      <section className="space-y-4">
        <h2 className="text-lg font-semibold">Charging Sessions State Machine</h2>
        <form
          onSubmit={handleSessionCreate}
          className="grid gap-3 rounded-xl border border-slate-800 bg-surface p-5 sm:grid-cols-4"
        >
          <select
            value={vehicleId || (vehiclesQuery.data?.[0]?.vehicleId ?? '')}
            onChange={(e) => { setVehicleId(e.target.value); }}
            className="rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm"
          >
            {(vehiclesQuery.data ?? []).map((v) => (
              <option key={v.vehicleId} value={v.vehicleId}>
                {v.label}
              </option>
            ))}
          </select>
          <select
            value={stationId || (stationsQuery.data?.[0]?.stationId ?? '')}
            onChange={(e) => { setStationId(e.target.value); }}
            className="rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm"
          >
            {(stationsQuery.data ?? []).map((s) => (
              <option key={s.stationId} value={s.stationId}>
                {s.stationId} ({s.maxKw} kW)
              </option>
            ))}
          </select>
          <input
            type="number"
            min="1"
            step="0.5"
            value={targetKwh}
            onChange={(e) => { setTargetKwh(e.target.value); }}
            className="rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm"
          />
          <button
            type="submit"
            disabled={createSession.isPending}
            className="rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-white"
          >
            Start Session (REQUESTED)
          </button>
        </form>
        {createSession.isError && <ErrorState error={createSession.error} />}
        {transition.isError && <ErrorState error={transition.error} />}

        {sessQuery.data.length === 0 ? (
          <EmptyState
            title="No charging sessions"
            description="Create a session above or run the ESP32 simulator to record sessions."
          />
        ) : (
          <div className="overflow-x-auto rounded-xl border border-slate-800 bg-surface">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 uppercase text-slate-400">
                <tr>
                  <th className="px-4 py-3">Session</th>
                  <th className="px-4 py-3">Vehicle / Station</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Target kWh</th>
                  <th className="px-4 py-3">Transitions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800 font-mono">
                {sessQuery.data.map((sess) => (
                  <tr key={sess.sessionId}>
                    <td className="px-4 py-3">{sess.sessionId}</td>
                    <td className="px-4 py-3">
                      {vehicleLabelById.get(sess.vehicleId) ?? sess.vehicleId} → {sess.stationId}
                    </td>
                    <td className="px-4 py-3 text-secondary">{sess.status}</td>
                    <td className="px-4 py-3">{sess.targetEnergyKwh.toFixed(2)}</td>
                    <td className="px-4 py-3 space-x-1.5">
                      {NEXT_TRANSITIONS[sess.status].map((nextStatus) => (
                        <button
                          key={nextStatus}
                          type="button"
                          onClick={() => {
                            transition.mutate({ id: sess.sessionId, target: nextStatus });
                          }}
                          className="rounded border border-slate-700 px-2 py-0.5 text-[11px] hover:bg-slate-800"
                        >
                          → {nextStatus}
                        </button>
                      ))}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold">Telemetry Stream</h2>
          <DataSourceBadge source={latestSource} />
        </div>
        {telQuery.data.length === 0 ? (
          <EmptyState
            title="No telemetry packets ingested yet"
            description="Provision a device key on the Chargers page and run packages/simulator to stream live ESP32 packets."
          />
        ) : (
          <div className="overflow-x-auto rounded-xl border border-slate-800 bg-surface">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 uppercase text-slate-400">
                <tr>
                  <th className="px-4 py-3">Station</th>
                  <th className="px-4 py-3">Seq</th>
                  <th className="px-4 py-3">V / A / kW</th>
                  <th className="px-4 py-3">Energy (kWh)</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Source</th>
                  <th className="px-4 py-3">Timestamp</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800 font-mono">
                {telQuery.data.map((t) => (
                  <tr key={t.docId}>
                    <td className="px-4 py-3">{t.stationId}</td>
                    <td className="px-4 py-3">{t.sequenceId}</td>
                    <td className="px-4 py-3">
                      {t.voltageV.toFixed(1)}V · {t.currentA.toFixed(1)}A · {t.powerKw.toFixed(2)}kW
                    </td>
                    <td className="px-4 py-3">{t.energyKwh.toFixed(3)}</td>
                    <td className="px-4 py-3">{t.status}</td>
                    <td className="px-4 py-3">
                      <DataSourceBadge source={t.source} />
                    </td>
                    <td className="px-4 py-3 text-slate-400">
                      {new Date(t.timestamp).toLocaleTimeString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

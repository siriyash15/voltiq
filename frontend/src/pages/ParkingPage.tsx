import { useQuery } from '@tanstack/react-query';
import { api, type StationRecord } from '../api/client.ts';
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
} from '../components/States.tsx';
import { useAuth } from '../hooks/useAuth.tsx';

export function ParkingPage() {
  const { token, profile } = useAuth();
  const stationsQuery = useQuery({
    queryKey: ['stations', profile?.orgId],
    queryFn: () => api.listStations(token ?? ''),
    enabled: Boolean(token && profile?.onboarded),
    refetchInterval: 10000,
  });

  if (stationsQuery.isPending) return <LoadingState message="Loading parking bays..." />;
  if (stationsQuery.isError) {
    return (
      <ErrorState error={stationsQuery.error} onRetry={() => { void stationsQuery.refetch(); }} />
    );
  }

  const stations = stationsQuery.data;
  const byLot = stations.reduce<Record<string, StationRecord[]>>((acc, st) => {
    const group = acc[st.lot] ?? [];
    group.push(st);
    acc[st.lot] = group;
    return acc;
  }, {});

  return (
    <div className="space-y-6">
      <PageHeader
        title="Parking Overview"
        subtitle="Real-time EVSE bay occupancy and power draw grouped by parking lot."
      />

      {stations.length === 0 ? (
        <EmptyState
          title="No parking bays configured"
          description="Add charging stations on the Chargers page to populate lot occupancy."
        />
      ) : (
        <div className="space-y-6">
          {Object.entries(byLot).map(([lot, lotStations]) => (
            <section
              key={lot}
              className="rounded-xl border border-slate-800 bg-surface p-6 space-y-4"
            >
              <div className="flex items-center justify-between">
                <h2 className="text-lg font-semibold">{lot}</h2>
                <span className="font-mono text-xs text-slate-400">
                  {lotStations.filter((s) => s.vehicleConnected).length} / {lotStations.length}{' '}
                  connected
                </span>
              </div>
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                {lotStations.map((st) => (
                  <div
                    key={st.stationId}
                    className={`rounded-xl border p-4 ${
                      st.status === 'FAULT'
                        ? 'border-rose-500/50 bg-rose-950/20'
                        : st.status === 'CHARGING'
                          ? 'border-secondary/50 bg-secondary/10'
                          : 'border-slate-700 bg-bg/70'
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-sm font-bold">{st.stationId}</span>
                      <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[10px]">
                        {st.status}
                      </span>
                    </div>
                    <div className="mt-1 text-xs text-slate-400">
                      {st.label} · {st.connectorType} · {st.maxKw} kW
                    </div>
                    <div className="mt-3 flex items-center justify-between font-mono text-xs">
                      <span className={st.vehicleConnected ? 'text-secondary' : 'text-slate-500'}>
                        {st.vehicleConnected ? 'EV Connected' : 'Bay Open'}
                      </span>
                      <span>{st.latestPowerKw.toFixed(2)} kW</span>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}

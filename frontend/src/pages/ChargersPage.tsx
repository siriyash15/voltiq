import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { KeyRound, Plus, Trash2 } from 'lucide-react';
import { useState, type SyntheticEvent } from 'react';
import { api, type ConnectorType, type DeviceProvisionPayload } from '../api/client.ts';
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
} from '../components/States.tsx';
import { useAuth } from '../hooks/useAuth.tsx';

export function ChargersPage() {
  const { token, profile } = useAuth();
  const queryClient = useQueryClient();

  const [stationId, setStationId] = useState('');
  const [label, setLabel] = useState('');
  const [lot, setLot] = useState('Lot-A');
  const [maxKw, setMaxKw] = useState('22');
  const [connectorType, setConnectorType] = useState<ConnectorType>('Type2');
  const [provisioned, setProvisioned] = useState<DeviceProvisionPayload | null>(null);

  const stationsQuery = useQuery({
    queryKey: ['stations', profile?.orgId],
    queryFn: () => api.listStations(token ?? ''),
    enabled: Boolean(token && profile?.onboarded),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      api.createStation(token ?? '', {
        stationId,
        label,
        lot,
        maxKw: Number(maxKw),
        connectorType,
        status: 'AVAILABLE',
      }),
    onSuccess: () => {
      setStationId('');
      setLabel('');
      void queryClient.invalidateQueries({ queryKey: ['stations'] });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteStation(token ?? '', id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['stations'] });
    },
  });

  const keyMutation = useMutation({
    mutationFn: (id: string) => api.provisionDeviceKey(token ?? '', id),
    onSuccess: (payload) => {
      setProvisioned(payload);
      void queryClient.invalidateQueries({ queryKey: ['stations'] });
    },
  });

  const handleSubmit = (e: SyntheticEvent) => {
    e.preventDefault();
    createMutation.mutate();
  };

  if (stationsQuery.isPending) return <LoadingState message="Loading chargers..." />;
  if (stationsQuery.isError) {
    return (
      <ErrorState error={stationsQuery.error} onRetry={() => { void stationsQuery.refetch(); }} />
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Chargers & Device Keys"
        subtitle="Manage EVSE stations and provision per-device SHA-256 hashed ingestion keys."
      />

      {provisioned && (
        <div className="rounded-xl border border-accent/50 bg-accent/10 p-4 text-sm">
          <div className="font-semibold text-accent">
            Device Key Provisioned for {provisioned.stationId} (shown once)
          </div>
          <div className="mt-1 font-mono text-xs text-slate-100 break-all">
            X-Org-Id: {profile?.orgId} | X-Device-Id: {provisioned.deviceId} | X-Device-Key:{' '}
            {provisioned.deviceKey}
          </div>
        </div>
      )}

      <form
        onSubmit={handleSubmit}
        className="grid gap-3 rounded-xl border border-slate-800 bg-surface p-5 sm:grid-cols-6"
      >
        <input
          required
          placeholder="Station ID (e.g. ST-01)"
          value={stationId}
          onChange={(e) => { setStationId(e.target.value); }}
          className="rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm"
        />
        <input
          required
          placeholder="Label (Bay 1)"
          value={label}
          onChange={(e) => { setLabel(e.target.value); }}
          className="rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm"
        />
        <input
          required
          placeholder="Lot"
          value={lot}
          onChange={(e) => { setLot(e.target.value); }}
          className="rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm"
        />
        <input
          required
          type="number"
          step="0.1"
          min="1"
          value={maxKw}
          onChange={(e) => { setMaxKw(e.target.value); }}
          className="rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm"
        />
        <select
          value={connectorType}
          onChange={(e) => { setConnectorType(e.target.value as ConnectorType); }}
          className="rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm"
        >
          <option value="Type2">Type2</option>
          <option value="CCS">CCS</option>
          <option value="CCS2">CCS2</option>
          <option value="J1772">J1772</option>
          <option value="NACS">NACS</option>
        </select>
        <button
          type="submit"
          disabled={createMutation.isPending}
          className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-white hover:bg-primary/90 disabled:opacity-50"
        >
          <Plus className="h-4 w-4" />
          Add Charger
        </button>
      </form>

      {createMutation.isError && <ErrorState error={createMutation.error} />}

      {stationsQuery.data.length === 0 ? (
        <EmptyState
          title="No chargers registered"
          description="Add at least one charger above to provision ESP32 device keys and run schedules."
        />
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-800 bg-surface">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-800 text-xs uppercase text-slate-400">
              <tr>
                <th className="px-4 py-3">Station</th>
                <th className="px-4 py-3">Lot</th>
                <th className="px-4 py-3">Spec</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Live Power / Energy</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {stationsQuery.data.map((st) => (
                <tr key={st.stationId}>
                  <td className="px-4 py-3 font-mono font-semibold">{st.stationId}</td>
                  <td className="px-4 py-3 text-slate-300">
                    {st.lot} · {st.label}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs">
                    {st.maxKw} kW ({st.connectorType})
                    {st.voltageV && st.maxCurrentA ? (
                      <span className="ml-1.5 text-slate-400">
                        · {st.voltageV}V / {st.maxCurrentA}A
                      </span>
                    ) : null}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs">{st.status}</td>
                  <td className="px-4 py-3 font-mono text-xs">
                    {st.latestPowerKw.toFixed(2)} kW / {st.latestEnergyKwh.toFixed(2)} kWh
                  </td>
                  <td className="px-4 py-3 text-right space-x-2">
                    <button
                      type="button"
                      onClick={() => { keyMutation.mutate(st.stationId); }}
                      className="inline-flex items-center gap-1 rounded border border-slate-700 px-2.5 py-1 text-xs hover:bg-slate-800"
                    >
                      <KeyRound className="h-3.5 w-3.5 text-accent" />
                      {st.hasDeviceKey ? 'Rotate Key' : 'Provision Key'}
                    </button>
                    <button
                      type="button"
                      onClick={() => { deleteMutation.mutate(st.stationId); }}
                      className="inline-flex items-center rounded border border-rose-500/30 px-2 py-1 text-xs text-rose-300 hover:bg-rose-950/40"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

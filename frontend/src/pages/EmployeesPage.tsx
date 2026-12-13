import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus, Trash2 } from 'lucide-react';
import { useState, type SyntheticEvent } from 'react';
import { api, type ConnectorType, type UserRole } from '../api/client.ts';
import { DatasetImportPanel } from '../components/DatasetImportPanel.tsx';
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
} from '../components/States.tsx';
import { useAuth } from '../hooks/useAuth.tsx';

function formatSlotClock(slot: number): string {
  const totalMinutes = 8 * 60 + slot * 15;
  const hh = String(Math.floor(totalMinutes / 60) % 24).padStart(2, '0');
  const mm = String(totalMinutes % 60).padStart(2, '0');
  return `${hh}:${mm}`;
}

export function EmployeesPage() {
  const { token, profile } = useAuth();
  const queryClient = useQueryClient();

  const [empEmail, setEmpEmail] = useState('');
  const [empName, setEmpName] = useState('');
  const [empDept, setEmpDept] = useState('Engineering');
  const [empRole, setEmpRole] = useState<UserRole>('employee');
  const [empPass, setEmpPass] = useState('');

  const [vehLabel, setVehLabel] = useState('');
  const [batteryKwh, setBatteryKwh] = useState('60');
  const [maxChargeKw, setMaxChargeKw] = useState('11');
  const [connectorType, setConnectorType] = useState<ConnectorType>('Type2');
  const [arrivalSoc, setArrivalSoc] = useState('0.25');
  const [targetSoc, setTargetSoc] = useState('0.55');
  const [arrivalSlot, setArrivalSlot] = useState('0');
  const [deadlineSlot, setDeadlineSlot] = useState('32');

  const empQuery = useQuery({
    queryKey: ['employees', profile?.orgId],
    queryFn: () => api.listEmployees(token ?? ''),
    enabled: Boolean(token && profile?.onboarded),
  });

  const vehQuery = useQuery({
    queryKey: ['vehicles', profile?.orgId],
    queryFn: () => api.listVehicles(token ?? ''),
    enabled: Boolean(token && profile?.onboarded),
  });

  const createEmp = useMutation({
    mutationFn: () =>
      api.createEmployee(token ?? '', {
        email: empEmail,
        displayName: empName,
        department: empDept,
        role: empRole,
        password: empPass,
      }),
    onSuccess: () => {
      setEmpEmail('');
      setEmpName('');
      setEmpPass('');
      void queryClient.invalidateQueries({ queryKey: ['employees'] });
    },
  });

  const createVeh = useMutation({
    mutationFn: () =>
      api.createVehicle(token ?? '', {
        label: vehLabel,
        batteryKwh: Number(batteryKwh),
        maxChargeKw: Number(maxChargeKw),
        connectorType,
        defaultArrivalSoc: Number(arrivalSoc),
        defaultTargetSoc: Number(targetSoc),
        arrivalSlot: Number(arrivalSlot),
        deadlineSlot: Number(deadlineSlot),
      }),
    onSuccess: () => {
      setVehLabel('');
      void queryClient.invalidateQueries({ queryKey: ['vehicles'] });
    },
  });

  const deleteVeh = useMutation({
    mutationFn: (id: string) => api.deleteVehicle(token ?? '', id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['vehicles'] });
    },
  });

  if (empQuery.isPending || vehQuery.isPending) {
    return <LoadingState message="Loading employees and fleet vehicles..." />;
  }
  if (empQuery.isError) return <ErrorState error={empQuery.error} />;
  if (vehQuery.isError) return <ErrorState error={vehQuery.error} />;

  const handleEmpSubmit = (e: SyntheticEvent) => {
    e.preventDefault();
    createEmp.mutate();
  };

  const handleVehSubmit = (e: SyntheticEvent) => {
    e.preventDefault();
    createVeh.mutate();
  };

  return (
    <div className="space-y-8">
      <PageHeader
        title="Employees & EV Fleet"
        subtitle="Manage corporate drivers (Firebase Auth org users) and EV charging profiles."
      />

      <DatasetImportPanel />

      <section className="space-y-4">
        <h2 className="text-lg font-semibold">EV Fleet Profiles</h2>
        <form
          onSubmit={handleVehSubmit}
          className="grid gap-3 rounded-xl border border-slate-800 bg-surface p-5 sm:grid-cols-4 lg:grid-cols-8"
        >
          <input
            required
            placeholder="Vehicle Label"
            value={vehLabel}
            onChange={(e) => { setVehLabel(e.target.value); }}
            className="rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm sm:col-span-2"
          />
          <input
            required
            type="number"
            step="1"
            min="10"
            title="Battery kWh"
            value={batteryKwh}
            onChange={(e) => { setBatteryKwh(e.target.value); }}
            className="rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm"
          />
          <input
            required
            type="number"
            step="0.1"
            min="3"
            title="Max Charge kW"
            value={maxChargeKw}
            onChange={(e) => { setMaxChargeKw(e.target.value); }}
            className="rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm"
          />
          <input
            required
            type="number"
            step="0.05"
            min="0"
            max="0.95"
            title="Arrival SoC"
            value={arrivalSoc}
            onChange={(e) => { setArrivalSoc(e.target.value); }}
            className="rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm"
          />
          <input
            required
            type="number"
            step="0.05"
            min="0.05"
            max="1"
            title="Target SoC"
            value={targetSoc}
            onChange={(e) => { setTargetSoc(e.target.value); }}
            className="rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm"
          />
          <div className="flex gap-1">
            <input
              required
              type="number"
              min="0"
              max="39"
              title="Arrival Slot"
              value={arrivalSlot}
              onChange={(e) => { setArrivalSlot(e.target.value); }}
              className="w-1/2 rounded-lg border border-slate-700 bg-bg px-2 py-2 text-sm"
            />
            <input
              required
              type="number"
              min="1"
              max="40"
              title="Deadline Slot"
              value={deadlineSlot}
              onChange={(e) => { setDeadlineSlot(e.target.value); }}
              className="w-1/2 rounded-lg border border-slate-700 bg-bg px-2 py-2 text-sm"
            />
          </div>
          <div className="flex gap-2">
            <select
              value={connectorType}
              onChange={(e) => { setConnectorType(e.target.value as ConnectorType); }}
              className="rounded-lg border border-slate-700 bg-bg px-2 py-2 text-xs"
            >
              <option value="Type2">Type2</option>
              <option value="CCS">CCS</option>
              <option value="CCS2">CCS2</option>
              <option value="J1772">J1772</option>
              <option value="NACS">NACS</option>
            </select>
            <button
              type="submit"
              disabled={createVeh.isPending}
              className="inline-flex flex-1 items-center justify-center gap-1 rounded-lg bg-primary px-3 py-2 text-xs font-semibold text-white"
            >
              <Plus className="h-4 w-4" />
              Add EV
            </button>
          </div>
        </form>
        {createVeh.isError && <ErrorState error={createVeh.error} />}

        {vehQuery.data.length === 0 ? (
          <EmptyState
            title="No EVs registered"
            description="Add corporate vehicles above so the optimizer can build scheduling problems."
          />
        ) : (
          <div className="overflow-x-auto rounded-xl border border-slate-800 bg-surface">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-800 text-xs uppercase text-slate-400">
                <tr>
                  <th className="px-4 py-3">Label</th>
                  <th className="px-4 py-3">Battery / Cap</th>
                  <th className="px-4 py-3">SoC Target</th>
                  <th className="px-4 py-3">Slots</th>
                  <th className="px-4 py-3 text-right">Remove</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {vehQuery.data.map((v) => (
                  <tr key={v.vehicleId}>
                    <td className="px-4 py-3">
                      <div className="font-medium text-slate-100">{v.label}</div>
                      <div className="mt-0.5 flex flex-wrap items-center gap-1.5 font-mono text-[11px] text-slate-400">
                        <span>{v.vehicleId}</span>
                        <span>· {v.connectorType}</span>
                        {v.source && (
                          <span className="rounded border border-slate-700 px-1.5 py-0.2 text-[10px] uppercase text-slate-300">
                            {v.source}
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-3 font-mono text-xs">
                      {v.batteryKwh} kWh · max {v.maxChargeKw} kW
                    </td>
                    <td className="px-4 py-3 font-mono text-xs">
                      {Math.round(v.defaultArrivalSoc * 100)}% →{' '}
                      {Math.round(v.defaultTargetSoc * 100)}% (
                      {((v.defaultTargetSoc - v.defaultArrivalSoc) * v.batteryKwh).toFixed(1)} kWh)
                    </td>
                    <td className="px-4 py-3 font-mono text-xs">
                      <div>
                        {formatSlotClock(v.arrivalSlot)}–{formatSlotClock(v.deadlineSlot)}
                      </div>
                      <div className="text-[11px] text-slate-500">
                        slots [{v.arrivalSlot}, {v.deadlineSlot})
                      </div>
                    </td>
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        onClick={() => { deleteVeh.mutate(v.vehicleId); }}
                        className="rounded border border-rose-500/30 p-1 text-rose-300 hover:bg-rose-950/40"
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
      </section>

      <section className="space-y-4">
        <h2 className="text-lg font-semibold">Organization Employees</h2>
        <form
          onSubmit={handleEmpSubmit}
          className="grid gap-3 rounded-xl border border-slate-800 bg-surface p-5 sm:grid-cols-6"
        >
          <input
            required
            type="email"
            placeholder="Email"
            value={empEmail}
            onChange={(e) => { setEmpEmail(e.target.value); }}
            className="rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm"
          />
          <input
            required
            placeholder="Display Name"
            value={empName}
            onChange={(e) => { setEmpName(e.target.value); }}
            className="rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm"
          />
          <input
            required
            placeholder="Department"
            value={empDept}
            onChange={(e) => { setEmpDept(e.target.value); }}
            className="rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm"
          />
          <select
            value={empRole}
            onChange={(e) => { setEmpRole(e.target.value as UserRole); }}
            className="rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm"
          >
            <option value="employee">employee</option>
            <option value="operator">operator</option>
            <option value="admin">admin</option>
          </select>
          <input
            required
            type="password"
            minLength={6}
            placeholder="Initial Password"
            value={empPass}
            onChange={(e) => { setEmpPass(e.target.value); }}
            className="rounded-lg border border-slate-700 bg-bg px-3 py-2 text-sm"
          />
          <button
            type="submit"
            disabled={createEmp.isPending}
            className="inline-flex items-center justify-center gap-1 rounded-lg bg-secondary px-4 py-2 text-xs font-semibold text-slate-950"
          >
            <Plus className="h-4 w-4" />
            Add User
          </button>
        </form>
        {createEmp.isError && <ErrorState error={createEmp.error} />}

        <div className="overflow-x-auto rounded-xl border border-slate-800 bg-surface">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-800 text-xs uppercase text-slate-400">
              <tr>
                <th className="px-4 py-3">Name</th>
                <th className="px-4 py-3">Email</th>
                <th className="px-4 py-3">Department</th>
                <th className="px-4 py-3">Role</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {empQuery.data.map((emp) => (
                <tr key={emp.employeeId}>
                  <td className="px-4 py-3 font-medium">
                    {emp.displayName}
                    {(emp.employeeId !== emp.uid || Boolean(emp.source)) && (
                      <span className="ml-1.5 font-mono text-xs text-slate-400">
                        ({emp.employeeId})
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs text-slate-300">{emp.email}</td>
                  <td className="px-4 py-3 text-slate-400">
                    {emp.department}
                    {emp.workShiftStart && emp.workShiftEnd && (
                      <span className="ml-2 font-mono text-[11px] text-slate-500">
                        {emp.workShiftStart}-{emp.workShiftEnd}
                        {emp.preferredDeparture ? ` (pref ${emp.preferredDeparture})` : ''}
                      </span>
                    )}
                    {emp.vehicleId && (
                      <span className="ml-2 font-mono text-[11px] text-primary">
                        [{emp.vehicleId}]
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs uppercase text-secondary">
                    {emp.role}
                    {emp.source && (
                      <span className="ml-2 rounded border border-slate-700 px-1.5 py-0.5 text-[10px] text-slate-300">
                        {emp.source}
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

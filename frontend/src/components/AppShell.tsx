import { useQuery } from '@tanstack/react-query';
import {
  Activity,
  BarChart3,
  BatteryCharging,
  Bell,
  Car,
  Cpu,
  LayoutDashboard,
  LogOut,
  ParkingSquare,
  Settings,
  UserCircle,
  Zap,
} from 'lucide-react';
import { NavLink, Outlet } from 'react-router-dom';
import { api } from '../api/client.ts';
import { useAuth } from '../hooks/useAuth.tsx';

const NAV_ITEMS = [
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/parking', label: 'Parking Overview', icon: ParkingSquare },
  { to: '/chargers', label: 'Chargers', icon: BatteryCharging },
  { to: '/employees', label: 'Employees & EVs', icon: Car },
  { to: '/optimization', label: 'Optimization Lab', icon: Cpu },
  { to: '/analytics', label: 'Analytics', icon: BarChart3 },
  { to: '/energy', label: 'Energy & Forecast', icon: Zap },
  { to: '/simulation', label: 'Simulation & Live', icon: Activity },
  { to: '/settings', label: 'Settings', icon: Settings },
  { to: '/profile', label: 'Profile', icon: UserCircle },
];

export function AppShell() {
  const { token, profile, logout } = useAuth();
  const notifQuery = useQuery({
    queryKey: ['notifications', profile?.orgId],
    queryFn: () => api.listNotifications(token ?? ''),
    enabled: Boolean(token && profile?.onboarded),
    refetchInterval: 15000,
  });

  const unreadCount = (notifQuery.data ?? []).filter((n) => !n.read).length;

  return (
    <div className="flex min-h-screen bg-bg text-slate-100">
      <aside className="flex w-64 shrink-0 flex-col border-r border-slate-800 bg-surface/80">
        <div className="flex items-center gap-2.5 border-b border-slate-800 px-5 py-4">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary/20 text-primary">
            <Zap className="h-5 w-5" />
          </div>
          <div>
            <div className="text-base font-bold tracking-tight text-slate-50">VoltIQ</div>
            <div className="truncate max-w-[160px] text-[11px] font-medium text-slate-300">
              {profile?.orgName ?? 'Workspace'}
            </div>
          </div>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition ${
                  isActive
                    ? 'bg-primary/15 text-primary border border-primary/30'
                    : 'text-slate-300 hover:bg-slate-800/80 hover:text-slate-100'
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="border-t border-slate-800 p-3 space-y-2">
          <div className="flex items-center justify-between rounded-lg bg-bg/70 px-3 py-2 text-xs">
            <span className="flex items-center gap-1.5 text-slate-300">
              <Bell className="h-3.5 w-3.5 text-accent" />
              Alerts
            </span>
            <span className="rounded-full bg-slate-800 px-2 py-0.5 font-mono text-[11px] text-slate-200">
              {unreadCount}
            </span>
          </div>
          <div className="flex items-center justify-between px-2 text-xs text-slate-400">
            <span className="truncate">{profile?.email ?? 'Signed-in User'}</span>
            <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] uppercase text-secondary">
              {profile?.role ?? 'none'}
            </span>
          </div>
          <button
            type="button"
            onClick={() => void logout()}
            className="flex w-full items-center justify-center gap-2 rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-300 hover:bg-slate-800"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign out
          </button>
        </div>
      </aside>

      <div className="flex-1 overflow-y-auto p-6 lg:p-8">
        <div className="mx-auto max-w-7xl space-y-6">
          <Outlet />
        </div>
      </div>
    </div>
  );
}

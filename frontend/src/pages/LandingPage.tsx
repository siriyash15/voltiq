import { useQuery } from '@tanstack/react-query';
import { ArrowRight, CheckCircle2, Cpu, ShieldCheck, Zap } from 'lucide-react';
import { Link } from 'react-router-dom';
import { api } from '../api/client.ts';
import { useAuth } from '../hooks/useAuth.tsx';

export function LandingPage() {
  const { profile } = useAuth();
  const contractsQuery = useQuery({
    queryKey: ['systemContracts'],
    queryFn: api.getContracts,
    retry: false,
  });

  return (
    <div className="min-h-screen bg-bg text-slate-100">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-6 py-6">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary/20 text-primary">
            <Zap className="h-5 w-5" />
          </div>
          <span className="text-xl font-bold tracking-tight">VoltIQ</span>
        </div>
        <div className="flex items-center gap-3">
          {profile?.onboarded ? (
            <Link
              to="/dashboard"
              className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-white hover:bg-primary/90"
            >
              Open Dashboard
              <ArrowRight className="h-4 w-4" />
            </Link>
          ) : (
            <Link
              to="/login"
              className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-white hover:bg-primary/90"
            >
              Sign In / Register
              <ArrowRight className="h-4 w-4" />
            </Link>
          )}
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-6 py-12 space-y-16">
        <section className="max-w-3xl space-y-6">
          <span className="inline-flex items-center rounded-full border border-secondary/40 bg-secondary/10 px-3 py-1 font-mono text-xs text-secondary">
            Classical vs. Quantum-Inspired EV Charging Benchmark Platform
          </span>
          <h1 className="text-4xl font-bold tracking-tight text-slate-50 sm:text-5xl">
            Corporate-office EV charging scheduled with mathematical honesty.
          </h1>
          <p className="text-lg text-slate-300">
            VoltIQ benchmarks 7 classical, exact MILP, and simulated quantum-inspired solvers on
            identical physical constraints—powered by real ACN-Data/Palo Alto sessions, Open-Meteo
            PV models, XGBoost demand forecasts, and Firebase org isolation.
          </p>
          <div className="flex flex-wrap gap-3">
            <Link
              to={profile?.onboarded ? '/optimization' : '/login'}
              className="inline-flex items-center gap-2 rounded-lg bg-primary px-5 py-2.5 text-sm font-semibold text-white hover:bg-primary/90"
            >
              Launch Optimization Lab
              <ArrowRight className="h-4 w-4" />
            </Link>
            <Link
              to="/login"
              className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-surface px-5 py-2.5 text-sm font-semibold text-slate-200 hover:bg-slate-800"
            >
              Onboard Organization
            </Link>
          </div>
        </section>

        <section className="grid gap-6 md:grid-cols-3">
          <div className="rounded-xl border border-slate-800 bg-surface p-6 space-y-3">
            <ShieldCheck className="h-6 w-6 text-secondary" />
            <h2 className="text-lg font-semibold">Independent Validator</h2>
            <p className="text-sm text-slate-400">
              No solver may self-certify feasibility. One shared <code>validate_schedule()</code>{' '}
              checks every hard constraint, and any repair reports both raw and repaired scores.
            </p>
          </div>
          <div className="rounded-xl border border-slate-800 bg-surface p-6 space-y-3">
            <Cpu className="h-6 w-6 text-primary" />
            <h2 className="text-lg font-semibold">7 Solvers, One Scorer</h2>
            <p className="text-sm text-slate-400">
              Compare EDF, Priority, Genetic Algorithm, PSO, HiGHS MILP, Simulated Annealing, and
              ≤12-qubit rolling-horizon QAOA (explicitly marked simulated on Qiskit Aer).
            </p>
          </div>
          <div className="rounded-xl border border-slate-800 bg-surface p-6 space-y-3">
            <CheckCircle2 className="h-6 w-6 text-accent" />
            <h2 className="text-lg font-semibold">Zero Fake Data</h2>
            <p className="text-sm text-slate-400">
              Every metric is computed from stored telemetry, sessions, and optimization runs. Every
              chart carries a <code>real</code> / <code>simulated</code> / <code>synthetic</code>{' '}
              source badge.
            </p>
          </div>
        </section>

        {contractsQuery.isSuccess && (
          <section className="rounded-xl border border-slate-800 bg-surface/70 p-6">
            <h3 className="text-sm font-semibold uppercase tracking-wider text-slate-400">
              Live API Domain Contract
            </h3>
            <div className="mt-4 grid gap-4 sm:grid-cols-4 text-sm">
              <div>
                <div className="text-slate-400">Working Day</div>
                <div className="font-mono text-slate-100">
                  {contractsQuery.data.defaultHorizonStartTime}–
                  {contractsQuery.data.defaultHorizonEndTime} (
                  {contractsQuery.data.defaultHorizonSlots} slots)
                </div>
              </div>
              <div>
                <div className="text-slate-400">Slot Resolution</div>
                <div className="font-mono text-slate-100">
                  {contractsQuery.data.slotDurationMinutes} minutes
                </div>
              </div>
              <div>
                <div className="text-slate-400">Discrete Power Levels</div>
                <div className="font-mono text-slate-100">
                  {contractsQuery.data.discretePowerLevelsKw.join(', ')} kW
                </div>
              </div>
              <div>
                <div className="text-slate-400">QAOA Subproblem Cap</div>
                <div className="font-mono text-accent">
                  ≤ {contractsQuery.data.maxQaoaSubproblemQubits} qubits (Aer)
                </div>
              </div>
            </div>
          </section>
        )}
      </main>
    </div>
  );
}

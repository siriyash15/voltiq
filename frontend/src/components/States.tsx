import { AlertTriangle, Inbox, Loader2 } from 'lucide-react';
import type { ReactNode } from 'react';
import type { DataSource } from '../api/client.ts';

const SOURCE_STYLE: Record<DataSource, { label: string; cls: string }> = {
  real: {
    label: 'SOURCE: LIVE / REAL',
    cls: 'border-secondary/40 bg-secondary/10 text-secondary',
  },
  simulated: {
    label: 'SOURCE: SIMULATED / REPLAY',
    cls: 'border-primary/40 bg-primary/10 text-primary',
  },
  synthetic: {
    label: 'SOURCE: SYNTHETIC',
    cls: 'border-accent/40 bg-accent/10 text-accent',
  },
};

export function DataSourceBadge({
  source,
  customLabel,
}: {
  source: DataSource | null | undefined;
  customLabel?: string;
}) {
  if (!source) {
    return (
      <span className="inline-flex items-center rounded-full border border-slate-700 bg-slate-800/70 px-2.5 py-0.5 font-mono text-[11px] text-slate-400">
        SOURCE: NONE
      </span>
    );
  }
  const style = SOURCE_STYLE[source];
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 font-mono text-[11px] font-medium ${style.cls}`}
    >
      {customLabel ?? style.label}
    </span>
  );
}

export function LoadingState({ message = 'Loading...' }: { message?: string }) {
  return (
    <div className="flex items-center justify-center gap-3 rounded-xl border border-slate-800 bg-surface/60 p-10 text-slate-300">
      <Loader2 className="h-5 w-5 animate-spin text-primary" />
      <span className="text-sm">{message}</span>
    </div>
  );
}

export function ErrorState({
  title = 'Failed to load data',
  error,
  onRetry,
}: {
  title?: string;
  error: unknown;
  onRetry?: () => void;
}) {
  const message = error instanceof Error ? error.message : 'Unexpected error';
  return (
    <div className="rounded-xl border border-rose-500/40 bg-rose-950/20 p-6 text-rose-200">
      <div className="flex items-start gap-3">
        <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-rose-400" />
        <div className="space-y-2">
          <h3 className="font-semibold">{title}</h3>
          <p className="text-sm text-rose-300/90">{message}</p>
          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="rounded-lg border border-rose-400/40 bg-rose-900/40 px-3 py-1.5 text-xs font-medium hover:bg-rose-900/70"
            >
              Retry
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-700 bg-surface/40 p-10 text-center">
      <Inbox className="h-8 w-8 text-slate-500" />
      <h3 className="mt-3 text-base font-semibold text-slate-200">{title}</h3>
      <p className="mt-1 max-w-md text-sm text-slate-400">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function PageHeader({
  title,
  subtitle,
  badge,
  actions,
}: {
  title: string;
  subtitle: string;
  badge?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-800 pb-4">
      <div>
        <div className="flex items-center gap-3">
          <h1 className="text-2xl font-bold tracking-tight text-slate-50">{title}</h1>
          {badge}
        </div>
        <p className="mt-1 text-sm text-slate-400">{subtitle}</p>
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </div>
  );
}

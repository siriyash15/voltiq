import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Database, FileSpreadsheet, Upload, X } from 'lucide-react';
import { useState, type ChangeEvent } from 'react';
import { api, type DatasetCatalogItem, type DatasetImportResult } from '../api/client.ts';
import { useAuth } from '../hooks/useAuth.tsx';
import { DataSourceBadge, ErrorState } from './States.tsx';

type SingleUploadFormat = 'fleet_multi_csv' | 'acn_json' | 'palo_alto_csv';

interface CsvPartFile {
  name: string;
  text: string;
  dataRows: number;
}

function countCsvDataRows(text: string): number {
  const lines = text
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter((l) => l.length > 0);
  return Math.max(0, lines.length - 1);
}

export function DatasetImportPanel({
  onImported,
}: {
  onImported?: (result: DatasetImportResult) => void;
}) {
  const { token, profile } = useAuth();
  const queryClient = useQueryClient();

  const [maxVehicles, setMaxVehicles] = useState('6');
  const [targetDate, setTargetDate] = useState('');
  const [replaceExisting, setReplaceExisting] = useState(true);
  const [singleFormat, setSingleFormat] = useState<SingleUploadFormat>('fleet_multi_csv');
  const [vehiclesCsv, setVehiclesCsv] = useState<CsvPartFile | null>(null);
  const [chargersCsv, setChargersCsv] = useState<CsvPartFile | null>(null);
  const [workersCsv, setWorkersCsv] = useState<CsvPartFile | null>(null);
  const [lastResult, setLastResult] = useState<DatasetImportResult | null>(null);

  const catalogQuery = useQuery({
    queryKey: ['datasetCatalog', profile?.orgId],
    queryFn: () => api.listDatasetCatalog(token ?? ''),
    enabled: Boolean(token && profile?.onboarded),
  });

  const handleSuccess = (res: DatasetImportResult) => {
    setLastResult(res);
    void queryClient.invalidateQueries({ queryKey: ['vehicles'] });
    void queryClient.invalidateQueries({ queryKey: ['stations'] });
    void queryClient.invalidateQueries({ queryKey: ['employees'] });
    void queryClient.invalidateQueries({ queryKey: ['dashboardAnalytics'] });
    onImported?.(res);
  };

  const importCatalog = useMutation({
    mutationFn: (item: DatasetCatalogItem) =>
      api.importCatalogDataset(token ?? '', {
        datasetKey: item.datasetKey,
        maxVehicles: item.format === 'fleet_multi_csv' ? null : Number(maxVehicles),
        targetDate: targetDate.trim() || null,
        replaceExistingVehicles: replaceExisting,
      }),
    onSuccess: handleSuccess,
  });

  const uploadDataset = useMutation({
    mutationFn: (payload: {
      filename: string;
      format: SingleUploadFormat;
      content?: string;
      vehiclesContent?: string | null;
      chargersContent?: string | null;
      workersContent?: string | null;
    }) =>
      api.uploadDataset(token ?? '', {
        filename: payload.filename,
        format: payload.format,
        content: payload.content ?? '',
        vehiclesContent: payload.vehiclesContent ?? null,
        chargersContent: payload.chargersContent ?? null,
        workersContent: payload.workersContent ?? null,
        maxVehicles: payload.format === 'fleet_multi_csv' ? null : Number(maxVehicles),
        targetDate: targetDate.trim() || null,
        replaceExistingVehicles: replaceExisting,
      }),
    onSuccess: handleSuccess,
  });

  const handleSingleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === 'string') {
        uploadDataset.mutate({
          filename: file.name,
          format: singleFormat,
          content: reader.result,
        });
      }
    };
    reader.readAsText(file);
    e.target.value = '';
  };

  const handlePartFileChange =
    (setter: (val: CsvPartFile | null) => void) => (e: ChangeEvent<HTMLInputElement>) => {
      const file = e.target.files?.[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        if (typeof reader.result === 'string') {
          setter({
            name: file.name,
            text: reader.result,
            dataRows: countCsvDataRows(reader.result),
          });
        }
      };
      reader.readAsText(file);
      e.target.value = '';
    };

  const handleThreePartSubmit = () => {
    if (!vehiclesCsv && !chargersCsv && !workersCsv) return;
    const names = [vehiclesCsv?.name, chargersCsv?.name, workersCsv?.name]
      .filter((x): x is string => Boolean(x))
      .join(' + ');
    uploadDataset.mutate({
      filename: names || '3-part-fleet-upload',
      format: 'fleet_multi_csv',
      vehiclesContent: vehiclesCsv?.text ?? null,
      chargersContent: chargersCsv?.text ?? null,
      workersContent: workersCsv?.text ?? null,
    });
  };

  const partCountSelected = [vehiclesCsv, chargersCsv, workersCsv].filter(Boolean).length;

  return (
    <section className="rounded-xl border border-slate-800 bg-surface p-5 space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Database className="h-4 w-4 text-secondary" />
          <h2 className="text-base font-semibold">
            Import Dataset (Built-in Scenarios &amp; 3-Part CSV Upload)
          </h2>
        </div>
        <span className="font-mono text-[11px] text-slate-400">
          SOURCE TAGGED PER DATASET (REAL vs SYNTHETIC)
        </span>
      </div>

      {/* Options Row */}
      <div className="flex flex-wrap items-end gap-4 text-xs">
        <label className="text-slate-300">
          Max EVs (Real Snapshots)
          <input
            type="number"
            min="1"
            max="50"
            value={maxVehicles}
            onChange={(e) => { setMaxVehicles(e.target.value); }}
            className="mt-1 block w-24 rounded-lg border border-slate-700 bg-bg px-3 py-1.5 text-sm"
          />
        </label>
        <label className="text-slate-300">
          Target Date (optional YYYY-MM-DD)
          <input
            type="text"
            placeholder="Auto peak day"
            value={targetDate}
            onChange={(e) => { setTargetDate(e.target.value); }}
            className="mt-1 block w-40 rounded-lg border border-slate-700 bg-bg px-3 py-1.5 text-sm"
          />
        </label>
        <label className="flex items-center gap-2 pb-1.5 text-slate-300">
          <input
            type="checkbox"
            checked={replaceExisting}
            onChange={(e) => { setReplaceExisting(e.target.checked); }}
          />
          Replace existing fleet on import
        </label>
      </div>

      {/* Built-in Catalog Datasets */}
      <div className="grid gap-3 md:grid-cols-3 lg:grid-cols-5">
        {(catalogQuery.data ?? []).map((item) => (
          <div
            key={item.datasetKey}
            className="flex flex-col justify-between rounded-lg border border-slate-800 bg-bg/70 p-4 space-y-3"
          >
            <div>
              <div className="flex flex-wrap items-center justify-between gap-1.5">
                <span className="font-semibold text-sm text-slate-100">{item.name}</span>
                <DataSourceBadge source={item.source} />
              </div>
              <p className="mt-1.5 text-xs text-slate-400">{item.description}</p>
            </div>
            <button
              type="button"
              disabled={!item.available || importCatalog.isPending}
              onClick={() => { importCatalog.mutate(item); }}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold disabled:opacity-50 ${
                item.source === 'real'
                  ? 'bg-secondary text-slate-950 hover:bg-secondary/90'
                  : 'bg-accent text-slate-950 hover:bg-accent/90'
              }`}
            >
              {importCatalog.isPending
                ? 'Importing...'
                : item.available
                  ? `Load ${item.name}`
                  : 'Snapshot Missing'}
            </button>
          </div>
        ))}
      </div>

      {/* 3-Part Separate CSV Upload */}
      <div className="rounded-xl border border-slate-700/80 bg-bg/60 p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <FileSpreadsheet className="h-4 w-4 text-primary" />
            <h3 className="text-sm font-semibold text-slate-100">
              Upload 3-Part Fleet Dataset (Vehicles + Chargers + Workers CSV)
            </h3>
          </div>
          <button
            type="button"
            disabled={uploadDataset.isPending || partCountSelected === 0}
            onClick={handleThreePartSubmit}
            className="rounded-lg bg-primary px-4 py-1.5 text-xs font-semibold text-white hover:bg-primary/90 disabled:opacity-40"
          >
            {uploadDataset.isPending
              ? 'Importing...'
              : `Upload Selected Parts (${String(partCountSelected)}/3)`}
          </button>
        </div>

        <div className="grid gap-3 md:grid-cols-3">
          <CsvUploadSlot
            partLabel="Part 1 · Vehicles CSV"
            columnsHint="vehicleId, workerId, batteryKwh, arrivalSoc, targetSoc, arrivalSlot, deadlineSlot, maxChargeKw, connectorType, source"
            selected={vehiclesCsv}
            onFileChange={handlePartFileChange(setVehiclesCsv)}
            onClear={() => { setVehiclesCsv(null); }}
          />
          <CsvUploadSlot
            partLabel="Part 2 · Chargers CSV"
            columnsHint="chargerId, stationId, lot, connectorType, maxKw, status, voltageV, maxCurrentA, source"
            selected={chargersCsv}
            onFileChange={handlePartFileChange(setChargersCsv)}
            onClear={() => { setChargersCsv(null); }}
          />
          <CsvUploadSlot
            partLabel="Part 3 · Workers CSV"
            columnsHint="workerId, workerName, department, email, workShiftStart, workShiftEnd, preferredDeparture, vehicleId, source"
            selected={workersCsv}
            onFileChange={handlePartFileChange(setWorkersCsv)}
            onClear={() => { setWorkersCsv(null); }}
          />
        </div>

        {/* Single Combined File Upload */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-800 pt-3 text-xs">
          <div className="flex items-center gap-2 text-slate-400">
            <Upload className="h-3.5 w-3.5 text-slate-300" />
            <span>
              Or upload a single combined file (all 3 headers in one CSV, ACN JSON, or Palo Alto CSV):
            </span>
          </div>
          <div className="flex items-center gap-2">
            <select
              value={singleFormat}
              onChange={(e) => { setSingleFormat(e.target.value as SingleUploadFormat); }}
              className="rounded-lg border border-slate-700 bg-surface px-2.5 py-1.5 text-xs"
            >
              <option value="fleet_multi_csv">Combined 3-Table CSV</option>
              <option value="acn_json">ACN JSON</option>
              <option value="palo_alto_csv">Palo Alto CSV</option>
            </select>
            <label className="cursor-pointer rounded-lg border border-primary/40 bg-primary/15 px-3 py-1.5 font-semibold text-primary hover:bg-primary/25">
              {uploadDataset.isPending ? 'Uploading...' : 'Choose Combined File'}
              <input
                type="file"
                accept=".json,.csv"
                onChange={handleSingleFileChange}
                className="hidden"
              />
            </label>
          </div>
        </div>
      </div>

      {importCatalog.isError && <ErrorState error={importCatalog.error} />}
      {uploadDataset.isError && <ErrorState error={uploadDataset.error} />}

      {lastResult && (
        <div className="rounded-lg border border-secondary/40 bg-secondary/10 px-4 py-3 text-xs text-slate-100">
          Imported <span className="font-semibold">{lastResult.datasetName}</span> (
          <code>{lastResult.targetDate}</code>, <code>source={lastResult.source}</code>):{' '}
          <span className="font-mono text-secondary">
            +{String(lastResult.vehiclesCreated)} vehicles, +{String(lastResult.stationsCreated)}{' '}
            stations, +{String(lastResult.employeesCreated)} workers
          </span>{' '}
          from {String(lastResult.sessionsParsed)} parsed rows/sessions (sha256{' '}
          <code>{lastResult.sha256.slice(0, 12)}...</code>).
        </div>
      )}
    </section>
  );
}

function CsvUploadSlot({
  partLabel,
  columnsHint,
  selected,
  onFileChange,
  onClear,
}: {
  partLabel: string;
  columnsHint: string;
  selected: CsvPartFile | null;
  onFileChange: (e: ChangeEvent<HTMLInputElement>) => void;
  onClear: () => void;
}) {
  return (
    <div className="flex flex-col justify-between rounded-lg border border-dashed border-slate-700 bg-surface/70 p-3.5 space-y-3">
      <div>
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-semibold text-slate-100">{partLabel}</span>
          {selected && (
            <button
              type="button"
              onClick={onClear}
              title="Remove file"
              className="rounded p-0.5 text-slate-400 hover:bg-slate-800 hover:text-slate-200"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
        <p className="mt-1 font-mono text-[10px] leading-relaxed text-slate-400 break-words">
          {columnsHint}
        </p>
      </div>
      {selected ? (
        <div className="rounded border border-secondary/40 bg-secondary/10 px-2.5 py-1.5 text-xs">
          <div className="truncate font-medium text-secondary">{selected.name}</div>
          <div className="font-mono text-[11px] text-slate-300">
            {String(selected.dataRows)} rows ready
          </div>
        </div>
      ) : (
        <label className="cursor-pointer rounded-lg border border-slate-700 bg-bg px-3 py-1.5 text-center text-xs font-medium text-slate-200 hover:border-primary hover:text-primary">
          Choose CSV
          <input type="file" accept=".csv" onChange={onFileChange} className="hidden" />
        </label>
      )}
    </div>
  );
}

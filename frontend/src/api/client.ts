import type { components } from './schema.d.ts';

export type ApiSchemas = components['schemas'];
export type ApiErrorResponse = ApiSchemas['ApiErrorResponse'];
export type HealthPayload = ApiSchemas['HealthPayload'];
export type SystemContractsPayload = ApiSchemas['SystemContractsPayload'];
export type DataSource = ApiSchemas['DataSource'];
export type SolverId = ApiSchemas['SolverId'];
export type UserRole = ApiSchemas['UserRole'];
export type ConnectorType = ApiSchemas['ConnectorType'];
export type StationStatus = ApiSchemas['StationStatus'];
export type SessionStatus = ApiSchemas['SessionStatus'];
export type OptimizationRunStatus = ApiSchemas['OptimizationRunStatus'];
export type NotificationSeverity = ApiSchemas['NotificationSeverity'];

export type AuthMePayload = ApiSchemas['AuthMePayload'];
export type OnboardOrgRequest = ApiSchemas['OnboardOrgRequest'];
export type OnboardOrgPayload = ApiSchemas['OnboardOrgPayload'];
export type EmployeeCreate = ApiSchemas['EmployeeCreate'];
export type EmployeeRecord = ApiSchemas['EmployeeRecord'];
export type VehicleCreate = ApiSchemas['VehicleCreate'];
export type VehicleRecord = ApiSchemas['VehicleRecord'];
export type StationCreate = ApiSchemas['StationCreate'];
export type StationRecord = ApiSchemas['StationRecord'];
export type DeviceProvisionPayload = ApiSchemas['DeviceProvisionPayload'];
export type SessionCreate = ApiSchemas['SessionCreate'];
export type SessionTransitionRequest = ApiSchemas['SessionTransitionRequest'];
export type SessionRecord = ApiSchemas['SessionRecord'];
export type TelemetryRecord = ApiSchemas['TelemetryRecord'];
export type OptimizationRunRequest = ApiSchemas['OptimizationRunRequest'];
export type OptimizationRunRecord = ApiSchemas['OptimizationRunRecord'];
export type OptimizationMetricsSummary = ApiSchemas['OptimizationMetricsSummary'];
export type SolverResultSummary = ApiSchemas['SolverResultSummary'];
export type SolverExecutionStatus = ApiSchemas['SolverExecutionStatus'];
export type SolverProgressItem = ApiSchemas['SolverProgressItem'];
export type AllocationItem = ApiSchemas['AllocationItem'];
export type ForecastGenerateRequest = ApiSchemas['ForecastGenerateRequest'];
export type ForecastRecord = ApiSchemas['ForecastRecord'];
export type DashboardAnalyticsPayload = ApiSchemas['DashboardAnalyticsPayload'];
export type ExplanationRecord = ApiSchemas['ExplanationRecord'];
export type NotificationRecord = ApiSchemas['NotificationRecord'];
export type SiteSettingsUpdate = ApiSchemas['SiteSettingsUpdate'];
export type SiteSettingsRecord = ApiSchemas['SiteSettingsRecord'];
export type TouPeriodSchema = ApiSchemas['TouPeriodSchema'];
export type DatasetCatalogItem = ApiSchemas['DatasetCatalogItem'];
export type DatasetImportRequest = ApiSchemas['DatasetImportRequest'];
export type DatasetUploadRequest = ApiSchemas['DatasetUploadRequest'];
export type DatasetImportResult = ApiSchemas['DatasetImportResult'];

export class ApiClientError extends Error {
  readonly code: string;
  readonly status: number;
  readonly details?: ApiErrorResponse['error']['details'];

  constructor(status: number, payload: ApiErrorResponse['error']) {
    super(payload.message);
    this.name = 'ApiClientError';
    this.status = status;
    this.code = payload.code;
    this.details = payload.details;
  }
}

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? '';

export async function apiRequest<TData>(
  path: string,
  init?: RequestInit & { token?: string | null },
): Promise<TData> {
  const headers = new Headers(init?.headers);
  headers.set('Content-Type', 'application/json');
  if (init?.token) {
    headers.set('Authorization', `Bearer ${init.token}`);
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers,
  });

  const json = (await response.json()) as
    | { ok: true; data: TData }
    | ApiErrorResponse;

  if (!response.ok || !json.ok) {
    if ('error' in json) {
      throw new ApiClientError(response.status, json.error);
    }
    throw new ApiClientError(response.status, {
      code: `HTTP_${String(response.status)}`,
      message: response.statusText || 'Request failed',
    });
  }

  return json.data;
}

export const api = {
  getHealth: () => apiRequest<HealthPayload>('/api/v1/health'),
  getContracts: () => apiRequest<SystemContractsPayload>('/api/v1/meta/contracts'),

  getMe: (token: string) => apiRequest<AuthMePayload>('/api/v1/auth/me', { token }),
  onboardOrg: (token: string, body: OnboardOrgRequest) =>
    apiRequest<OnboardOrgPayload>('/api/v1/auth/onboard', {
      method: 'POST',
      token,
      body: JSON.stringify(body),
    }),

  getDashboardAnalytics: (token: string) =>
    apiRequest<DashboardAnalyticsPayload>('/api/v1/analytics/dashboard', { token }),

  listStations: (token: string) => apiRequest<StationRecord[]>('/api/v1/stations', { token }),
  createStation: (token: string, body: StationCreate) =>
    apiRequest<StationRecord>('/api/v1/stations', {
      method: 'POST',
      token,
      body: JSON.stringify(body),
    }),
  deleteStation: (token: string, stationId: string) =>
    apiRequest<Record<string, string>>(`/api/v1/stations/${encodeURIComponent(stationId)}`, {
      method: 'DELETE',
      token,
    }),
  provisionDeviceKey: (token: string, stationId: string) =>
    apiRequest<DeviceProvisionPayload>(
      `/api/v1/stations/${encodeURIComponent(stationId)}/device-key`,
      { method: 'POST', token },
    ),

  listEmployees: (token: string) =>
    apiRequest<EmployeeRecord[]>('/api/v1/employees', { token }),
  createEmployee: (token: string, body: EmployeeCreate) =>
    apiRequest<EmployeeRecord>('/api/v1/employees', {
      method: 'POST',
      token,
      body: JSON.stringify(body),
    }),
  deleteEmployee: (token: string, employeeId: string) =>
    apiRequest<Record<string, string>>(`/api/v1/employees/${encodeURIComponent(employeeId)}`, {
      method: 'DELETE',
      token,
    }),

  listVehicles: (token: string) => apiRequest<VehicleRecord[]>('/api/v1/vehicles', { token }),
  createVehicle: (token: string, body: VehicleCreate) =>
    apiRequest<VehicleRecord>('/api/v1/vehicles', {
      method: 'POST',
      token,
      body: JSON.stringify(body),
    }),
  deleteVehicle: (token: string, vehicleId: string) =>
    apiRequest<Record<string, string>>(`/api/v1/vehicles/${encodeURIComponent(vehicleId)}`, {
      method: 'DELETE',
      token,
    }),

  listSessions: (token: string) => apiRequest<SessionRecord[]>('/api/v1/sessions', { token }),
  createSession: (token: string, body: SessionCreate) =>
    apiRequest<SessionRecord>('/api/v1/sessions', {
      method: 'POST',
      token,
      body: JSON.stringify(body),
    }),
  transitionSession: (token: string, sessionId: string, body: SessionTransitionRequest) =>
    apiRequest<SessionRecord>(
      `/api/v1/sessions/${encodeURIComponent(sessionId)}/transition`,
      {
        method: 'POST',
        token,
        body: JSON.stringify(body),
      },
    ),

  listTelemetry: (token: string, stationId?: string) => {
    const qs = stationId ? `?stationId=${encodeURIComponent(stationId)}` : '';
    return apiRequest<TelemetryRecord[]>(`/api/v1/telemetry${qs}`, { token });
  },

  listOptimizationRuns: (token: string) =>
    apiRequest<OptimizationRunRecord[]>('/api/v1/optimization/runs', { token }),
  createOptimizationRun: (token: string, body: OptimizationRunRequest) =>
    apiRequest<OptimizationRunRecord>('/api/v1/optimization/runs', {
      method: 'POST',
      token,
      body: JSON.stringify(body),
    }),
  getOptimizationRun: (token: string, runId: string) =>
    apiRequest<OptimizationRunRecord>(
      `/api/v1/optimization/runs/${encodeURIComponent(runId)}`,
      { token },
    ),

  generateExplanation: (token: string, runId: string) =>
    apiRequest<ExplanationRecord>(
      `/api/v1/explanations/runs/${encodeURIComponent(runId)}`,
      { method: 'POST', token },
    ),
  getExplanation: (token: string, runId: string) =>
    apiRequest<ExplanationRecord>(
      `/api/v1/explanations/runs/${encodeURIComponent(runId)}`,
      { token },
    ),

  getLatestForecast: (token: string) =>
    apiRequest<ForecastRecord>('/api/v1/forecasts/latest', { token }),
  generateForecast: (token: string, body: ForecastGenerateRequest) =>
    apiRequest<ForecastRecord>('/api/v1/forecasts/generate', {
      method: 'POST',
      token,
      body: JSON.stringify(body),
    }),

  listNotifications: (token: string) =>
    apiRequest<NotificationRecord[]>('/api/v1/notifications', { token }),
  markNotificationRead: (token: string, notificationId: string) =>
    apiRequest<NotificationRecord>(
      `/api/v1/notifications/${encodeURIComponent(notificationId)}/read`,
      { method: 'POST', token },
    ),

  getSettings: (token: string) => apiRequest<SiteSettingsRecord>('/api/v1/settings', { token }),
  updateSettings: (token: string, body: SiteSettingsUpdate) =>
    apiRequest<SiteSettingsRecord>('/api/v1/settings', {
      method: 'PUT',
      token,
      body: JSON.stringify(body),
    }),

  listDatasetCatalog: (token: string) =>
    apiRequest<DatasetCatalogItem[]>('/api/v1/datasets/catalog', { token }),
  importCatalogDataset: (token: string, body: DatasetImportRequest) =>
    apiRequest<DatasetImportResult>('/api/v1/datasets/import', {
      method: 'POST',
      token,
      body: JSON.stringify(body),
    }),
  uploadDataset: (token: string, body: DatasetUploadRequest) =>
    apiRequest<DatasetImportResult>('/api/v1/datasets/upload', {
      method: 'POST',
      token,
      body: JSON.stringify(body),
    }),
};

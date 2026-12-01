import type {
  Comparison,
  Experiment,
  ExperimentDetail,
  JudgeReport,
  KnownConfig,
  RunStarted,
  TaskInfo,
  TrialDetail,
} from './types';

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.message ?? `${res.status} ${res.statusText}`);
  }
  return res.json() as Promise<T>;
}

const post = <T>(path: string, body: unknown) => request<T>(path, { method: 'POST', body: JSON.stringify(body) });
const q = encodeURIComponent;

export const api = {
  experiments: () => request<Experiment[]>('/experiments'),
  experiment: (id: string) => request<ExperimentDetail>(`/experiments/${q(id)}`),
  compare: (id: string, a: string, b: string) =>
    request<Comparison>(`/experiments/${q(id)}/compare?a=${q(a)}&b=${q(b)}`),
  log: (id: string) => request<{ running: boolean; log: string }>(`/experiments/${q(id)}/log`),
  startExperiment: (body: unknown) => post<RunStarted>('/experiments', body),
  configs: () => request<KnownConfig[]>('/configs'),
  createConfig: (body: unknown) => post<KnownConfig>('/configs', body),
  tasks: () => request<TaskInfo[]>('/tasks'),
  trial: (id: string) => request<TrialDetail>(`/trials/${q(id)}`),
  judgeReports: () => request<JudgeReport[]>('/judge'),
  exportUrl: (id: string, format: 'json' | 'csv') => `/api/experiments/${q(id)}/export?format=${format}`,
};

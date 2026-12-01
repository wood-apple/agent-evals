export function pct(value: number | null | undefined, digits = 0): string {
  return value === null || value === undefined ? '—' : `${(value * 100).toFixed(digits)}%`;
}

export function pp(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—';
  const points = value * 100;
  return `${points > 0 ? '+' : ''}${points.toFixed(1)} pp`;
}

export function usd(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—';
  return value < 0.01 ? `$${value.toFixed(4)}` : `$${value.toFixed(2)}`;
}

export function seconds(ms: number | null | undefined): string {
  return ms === null || ms === undefined ? '—' : `${(ms / 1000).toFixed(1)}s`;
}

export function tokens(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—';
  return value >= 1000 ? `${(value / 1000).toFixed(1)}k` : String(Math.round(value));
}

export function pValue(value: number): string {
  return value < 0.001 ? '< 0.001' : value.toFixed(3);
}

export function duration(ms: number): string {
  const total = Math.max(0, Math.round(ms / 1000));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h) return `${h}h ${m}m`;
  if (m) return `${m}m ${s}s`;
  return `${s}s`;
}

export function runDuration(
  experiment: { created_at: string; last_finished_at?: string | null; running: boolean; status: string },
  now = Date.now(),
): string {
  const start = Date.parse(experiment.created_at);
  const live = experiment.running || experiment.status === 'running';
  const end = live ? now : experiment.last_finished_at ? Date.parse(experiment.last_finished_at) : start;
  return `${duration(end - start)}${live ? ' so far' : ''}`;
}

export function configName(config: { label: string; id: string } | undefined): string {
  if (!config) return '?';
  return config.label || config.id;
}

export function trialOutcome(trial: { status: string; passed: boolean | null }): 'pass' | 'fail' | 'error' {
  if (trial.status === 'error') return 'error';
  return trial.passed ? 'pass' : 'fail';
}

export interface Criterion {
  passed: boolean;
  reason: string;
}

export interface JudgeDetail {
  score: number;
  total: number;
  threshold: number;
  criteria: Criterion[];
}

const JUDGE_HEADER = /^(\d+)\/(\d+), need (\d+)\.\s*/;
const CRITERION = /(?:^|;\s)(\d+)\. (ok|FAIL): /g;

export function parseJudgeDetail(detail: string): JudgeDetail | undefined {
  const header = JUDGE_HEADER.exec(detail);
  if (!header) return undefined;
  const body = detail.slice(header[0].length);
  const marks = [...body.matchAll(CRITERION)];
  const criteria = marks.map((mark, i) => {
    const start = mark.index + mark[0].length;
    const end = i + 1 < marks.length ? marks[i + 1].index : body.length;
    return { passed: mark[2] === 'ok', reason: body.slice(start, end).trim() };
  });
  return { score: Number(header[1]), total: Number(header[2]), threshold: Number(header[3]), criteria };
}

export function finalAnswer(text: string | null | undefined): string | null {
  const lines = (text ?? '').split('\n').reverse();
  for (const line of lines) {
    const cleaned = line.trim().replace(/^[*_` ]+|[*_` ]+$/g, '');
    if (cleaned.toUpperCase().startsWith('ANSWER:')) return cleaned.slice('ANSWER:'.length).trim();
  }
  return null;
}

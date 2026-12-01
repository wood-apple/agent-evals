import type { Row } from './db.service';

export interface ConfigSummary {
  config_id: string;
  trials: number;
  ok: number;
  passed: number;
  errors: number;
  pass_rate: number | null;
  total_cost_usd: number;
  mean_cost_usd: number | null;
  mean_latency_ms: number | null;
  mean_input_tokens: number | null;
  mean_output_tokens: number | null;
  failure_categories: Record<string, number>;
}

export interface TaskCell {
  passed: number;
  failed: number;
  errors: number;
}

export interface TaskRow {
  task_id: string;
  by_config: Record<string, TaskCell>;
}

const mean = (values: number[]) => (values.length ? values.reduce((a, b) => a + b, 0) / values.length : null);

export function summarize(configId: string, trials: Row[]): ConfigSummary {
  const mine = trials.filter((t) => t.config_id === configId);
  const ok = mine.filter((t) => t.status === 'ok');
  const failureCategories: Record<string, number> = {};
  for (const trial of mine) {
    if (trial.passed === true || !trial.failure_category) continue;
    const category = String(trial.failure_category);
    failureCategories[category] = (failureCategories[category] ?? 0) + 1;
  }
  const passed = ok.filter((t) => t.passed === true).length;
  const totalCost = mine.reduce((sum, t) => sum + Number(t.cost_usd), 0);
  return {
    config_id: configId,
    trials: mine.length,
    ok: ok.length,
    passed,
    errors: mine.length - ok.length,
    pass_rate: ok.length ? passed / ok.length : null,
    total_cost_usd: totalCost,
    mean_cost_usd: ok.length ? mean(ok.map((t) => Number(t.cost_usd))) : null,
    mean_latency_ms: mean(ok.map((t) => Number(t.latency_ms))),
    mean_input_tokens: mean(ok.map((t) => Number(t.input_tokens))),
    mean_output_tokens: mean(ok.map((t) => Number(t.output_tokens))),
    failure_categories: failureCategories,
  };
}

export function taskGrid(taskIds: string[], configIds: string[], trials: Row[]): TaskRow[] {
  const rows = new Map<string, TaskRow>(
    taskIds.map((taskId) => [
      taskId,
      {
        task_id: taskId,
        by_config: Object.fromEntries(configIds.map((id) => [id, { passed: 0, failed: 0, errors: 0 }])),
      },
    ]),
  );
  for (const trial of trials) {
    const cell = rows.get(String(trial.task_id))?.by_config[String(trial.config_id)];
    if (!cell) continue;
    if (trial.status !== 'ok') cell.errors += 1;
    else if (trial.passed) cell.passed += 1;
    else cell.failed += 1;
  }
  return [...rows.values()];
}

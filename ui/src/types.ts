export interface Settings {
  temperature: number;
  max_steps: number;
  max_tokens: number;
  thinking: boolean | null;
  memory: boolean;
  skills: string[];
  tools: string[];
}

export interface Config {
  id: string;
  harness: string;
  model: string;
  label: string;
  settings: Partial<Settings>;
  created_at?: string;
}

export interface KnownConfig extends Config {
  file: string | null;
  saved_at: string | null;
}

export interface Trial {
  id: string;
  experiment_id: string;
  task_id: string;
  task_version: string;
  config_id: string;
  trial_index: number;
  status: 'ok' | 'error';
  passed: boolean | null;
  score: number | null;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  latency_ms: number;
  error: string | null;
  failure_category: string | null;
  finished_at: string;
}

export interface Experiment {
  id: string;
  name: string;
  task_ids: string[];
  config_ids: string[];
  n_trials: number;
  seed: number;
  status: string;
  created_at: string;
  planned: number;
  running: boolean;
  finished: number;
  errors?: number;
  passed_trials?: number;
  cost_usd?: number;
  last_finished_at: string | null;
}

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

export interface ExperimentDetail extends Experiment {
  configs: Config[];
  summaries: ConfigSummary[];
  tasks: { task_id: string; by_config: Record<string, TaskCell> }[];
  trials: Trial[];
}

export interface PairComparison {
  a_id: string;
  b_id: string;
  a_label: string;
  b_label: string;
  error?: string;
  tasks?: number;
  pairs?: number;
  pass_rate_a?: number;
  pass_rate_b?: number;
  diff?: number;
  ci_low?: number;
  ci_high?: number;
  only_a?: number;
  only_b?: number;
  p_value?: number;
  verdict?: string;
  per_task?: { task_id: string; pairs: number; pass_rate_a: number; pass_rate_b: number }[];
}

export interface Comparison {
  experiment_id: string;
  comparisons: PairComparison[];
}

export interface TraceEvent {
  type: string;
  [key: string]: unknown;
}

export interface Grade {
  grader: string;
  passed: boolean;
  required: boolean;
  detail: string;
}

export interface TrialDetail extends Trial {
  events: TraceEvent[];
  grades: Grade[];
  config: Config;
  experiment_name: string;
}

export interface GraderSpec {
  type: string;
  required?: boolean;
  [key: string]: unknown;
}

export interface TaskInfo {
  id: string;
  title: string;
  category: string;
  version: string;
  sessions: string[];
  graders: GraderSpec[];
  timeout_s: number;
  expected_tools: string[];
  fixtures: string[];
  needs_judge: boolean;
}

export interface JudgeReport {
  name: string;
  modified: string;
  judge: string | null;
  labels: number | null;
  agreement: number | null;
  kappa: number | null;
  too_strict: number | null;
  too_lenient: number | null;
  errors: number | null;
  cost_usd: number | null;
  disagreements: { id: string; outcome: string; detail: string }[];
}

export interface RunStarted {
  experimentId: string;
  planned: number;
  resumed: boolean;
}

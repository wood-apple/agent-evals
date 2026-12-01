import { useEffect, useState } from 'react';
import { api } from '../api';
import { CiBar } from '../components/CiBar';
import { TrialGrid } from '../components/TrialGrid';
import { configName, pct, pp, pValue, runDuration, seconds, tokens, usd } from '../format';
import { useData } from '../useData';
import type { Config, ConfigSummary, PairComparison } from '../types';

export function ExperimentPage({ id }: { id: string }) {
  const experiment = useData(() => api.experiment(id), [id], 5000);
  const e = experiment.data;
  const [a, setA] = useState<string>();
  const [b, setB] = useState<string>();

  useEffect(() => {
    if (e && !a) {
      setA(e.config_ids[0]);
      setB(e.config_ids[1] ?? e.config_ids[0]);
    }
  }, [e, a]);

  if (experiment.error) return <p className="error">{experiment.error}</p>;
  if (!e) return <p className="muted">Loading…</p>;
  const status = e.running ? 'running' : e.status;

  return (
    <>
      <h2>{e.name}</h2>
      <p className="muted mono">
        {e.id} · {e.task_ids.length} tasks × {e.config_ids.length} configs × {e.n_trials} trials ·{' '}
        <span className={`badge status-${status}`}>{status}</span> · {e.finished} / {e.planned} done · ran{' '}
        {runDuration(e)} · <a href={api.exportUrl(id, 'json')}>export JSON</a> ·{' '}
        <a href={api.exportUrl(id, 'csv')}>export CSV</a>
      </p>
      <progress value={e.finished} max={e.planned} className="wide" />

      <section className="card">
        <h3>Configs</h3>
        <SummaryTable configs={e.configs} summaries={e.summaries} />
        <FailureTable configs={e.configs} summaries={e.summaries} />
      </section>

      {e.config_ids.length > 1 && a && b && (
        <section className="card">
          <h3>Comparison</h3>
          <div className="row">
            <ConfigPicker label="A (baseline)" configs={e.configs} value={a} onChange={setA} />
            <ConfigPicker label="B (candidate)" configs={e.configs} value={b} onChange={setB} />
          </div>
          {a === b ? (
            <p className="muted">Pick two different configs.</p>
          ) : (
            <ComparisonView experimentId={id} a={a} b={b} refreshKey={e.finished} />
          )}
        </section>
      )}

      <section className="card">
        <h3>Trials</h3>
        <p className="muted">
          ✓ passed · ✗ failed (counts against the config) · ! infrastructure error (excluded from pass rates and rerun
          on resume). Click a trial to see its trajectory.
        </p>
        <TrialGrid taskIds={e.task_ids} configs={e.configs} trials={e.trials} />
      </section>
      <RunLog id={id} />
    </>
  );
}

function SummaryTable({ configs, summaries }: { configs: Config[]; summaries: ConfigSummary[] }) {
  return (
    <table>
      <thead>
        <tr>
          <th>Config</th>
          <th>Pass rate</th>
          <th>Passed</th>
          <th>Cost / trial</th>
          <th>Total cost</th>
          <th>Latency</th>
          <th>Tokens in / out</th>
          <th>Infra errors</th>
        </tr>
      </thead>
      <tbody>
        {summaries.map((s) => {
          const config = configs.find((c) => c.id === s.config_id);
          return (
            <tr key={s.config_id}>
              <td>
                {configName(config)}
                <div className="muted mono">
                  {config?.harness} · {config?.model}
                </div>
              </td>
              <td>{pct(s.pass_rate, 1)}</td>
              <td>
                {s.passed} / {s.ok}
              </td>
              <td>{usd(s.mean_cost_usd)}</td>
              <td>{usd(s.total_cost_usd)}</td>
              <td>{seconds(s.mean_latency_ms)}</td>
              <td>
                {tokens(s.mean_input_tokens)} / {tokens(s.mean_output_tokens)}
              </td>
              <td>{s.errors}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function FailureTable({ configs, summaries }: { configs: Config[]; summaries: ConfigSummary[] }) {
  const categories = [...new Set(summaries.flatMap((s) => Object.keys(s.failure_categories)))].sort();
  if (categories.length === 0) return null;
  return (
    <>
      <h4>Why trials failed</h4>
      <table className="compact">
        <thead>
          <tr>
            <th>Category</th>
            {summaries.map((s) => (
              <th key={s.config_id}>{configName(configs.find((c) => c.id === s.config_id))}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {categories.map((category) => (
            <tr key={category}>
              <td>{category.replaceAll('_', ' ')}</td>
              {summaries.map((s) => (
                <td key={s.config_id}>{s.failure_categories[category] ?? 0}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

function ConfigPicker(props: { label: string; configs: Config[]; value: string; onChange: (id: string) => void }) {
  return (
    <label className="picker">
      {props.label}
      <select value={props.value} onChange={(e) => props.onChange(e.target.value)}>
        {props.configs.map((c) => (
          <option key={c.id} value={c.id}>
            {configName(c)}
          </option>
        ))}
      </select>
    </label>
  );
}

function ComparisonView(props: { experimentId: string; a: string; b: string; refreshKey: number }) {
  const { experimentId, a, b, refreshKey } = props;
  const comparison = useData(() => api.compare(experimentId, a, b), [experimentId, a, b, refreshKey]);
  if (comparison.error) return <p className="error">{comparison.error}</p>;
  const c = comparison.data?.comparisons[0];
  if (!c) return <p className="muted">Computing…</p>;
  if (c.error) return <p className="muted">{c.error}</p>;
  return (
    <>
      <Verdict c={c} />
      <h4>Per task</h4>
      <p className="muted">Pass rates on paired trials only. Single tasks rarely carry enough trials to mean much on their own.</p>
      <table className="compact">
        <thead>
          <tr>
            <th>Task</th>
            <th>Pairs</th>
            <th>A</th>
            <th>B</th>
            <th>B − A</th>
          </tr>
        </thead>
        <tbody>
          {(c.per_task ?? []).map((row) => {
            const delta = row.pass_rate_b - row.pass_rate_a;
            return (
              <tr key={row.task_id}>
                <td className="mono">{row.task_id}</td>
                <td>{row.pairs}</td>
                <td>{pct(row.pass_rate_a)}</td>
                <td>{pct(row.pass_rate_b)}</td>
                <td className={delta > 0 ? 'good' : delta < 0 ? 'bad' : 'muted'}>{pp(delta)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </>
  );
}

function Verdict({ c }: { c: PairComparison }) {
  const diff = c.diff ?? 0;
  const low = c.ci_low ?? 0;
  const high = c.ci_high ?? 0;
  const tone = low > 0 || high < 0 ? 'clear' : 'noise';
  return (
    <div className="verdict-box">
      <div>
        <p className={`verdict ${tone}`}>{c.verdict}</p>
        <p>
          A <strong>{c.a_label}</strong> {pct(c.pass_rate_a, 1)} · B <strong>{c.b_label}</strong> {pct(c.pass_rate_b, 1)}
        </p>
        <p>
          B − A: <strong>{pp(diff)}</strong>, 95% CI [{pp(low)}, {pp(high)}] (paired bootstrap over {c.tasks} tasks,{' '}
          {c.pairs} trial pairs)
        </p>
        <p className="muted">
          McNemar on paired trials: {c.only_a} pairs only A passed, {c.only_b} only B passed, p = {pValue(c.p_value ?? 1)}.
        </p>
      </div>
      <CiBar delta={diff} low={low} high={high} />
    </div>
  );
}

function RunLog({ id }: { id: string }) {
  const log = useData(() => api.log(id), [id], 5000);
  if (!log.data?.log) return null;
  return (
    <details className="card" open={log.data.running}>
      <summary>Worker log{log.data.running ? ' (running)' : ''}</summary>
      <pre>{log.data.log}</pre>
    </details>
  );
}

import { useState, type FormEvent } from 'react';
import { api } from '../api';
import { configName, pct, runDuration, usd } from '../format';
import { href } from '../router';
import { useData } from '../useData';

const statusOf = (e: { running: boolean; status: string }) => (e.running ? 'running' : e.status);

export function ExperimentsPage() {
  const experiments = useData(api.experiments, [], 5000);
  return (
    <>
      <h2>Experiments</h2>
      {experiments.error && <p className="error">{experiments.error}</p>}
      <table>
        <thead>
          <tr>
            <th>Name</th>
            <th>Status</th>
            <th>Progress</th>
            <th>Pass rate</th>
            <th>Errors</th>
            <th>Cost</th>
            <th>Duration</th>
            <th>Created</th>
          </tr>
        </thead>
        <tbody>
          {(experiments.data ?? []).map((e) => {
            const ok = e.finished - (e.errors ?? 0);
            return (
              <tr key={e.id}>
                <td>
                  <a href={href('experiment', e.id)}>{e.name}</a>
                  <div className="muted mono">
                    {e.id} · {e.task_ids.length} tasks × {e.config_ids.length} configs × {e.n_trials}
                  </div>
                </td>
                <td>
                  <span className={`badge status-${statusOf(e)}`}>{statusOf(e)}</span>
                </td>
                <td>
                  {e.finished} / {e.planned}
                  <progress value={e.finished} max={e.planned} />
                </td>
                <td>{ok > 0 ? pct((e.passed_trials ?? 0) / ok) : '—'}</td>
                <td>{e.errors}</td>
                <td>{usd(e.cost_usd)}</td>
                <td>{runDuration(e)}</td>
                <td className="muted">{new Date(e.created_at).toLocaleString()}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {experiments.data?.length === 0 && <p className="muted">No experiments yet.</p>}
      <NewExperimentForm />
    </>
  );
}

function NewExperimentForm() {
  const configs = useData(api.configs, []);
  const tasks = useData(api.tasks, []);
  const [name, setName] = useState('');
  const [selected, setSelected] = useState<string[]>([]);
  const [taskIds, setTaskIds] = useState<string[]>([]);
  const [trials, setTrials] = useState(3);
  const [budget, setBudget] = useState('2');
  const [concurrency, setConcurrency] = useState(4);
  const [judge, setJudge] = useState('');
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);

  const gradable = (tasks.data ?? []).filter((t) => judge || !t.needs_judge);
  const chosen = taskIds.length ? taskIds.filter((id) => gradable.some((t) => t.id === id)) : gradable.map((t) => t.id);
  const toggle = (list: string[], id: string) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      const { experimentId } = await api.startExperiment({
        name,
        configIds: selected,
        taskIds: taskIds.length ? chosen : undefined,
        trials,
        concurrency,
        budgetUsd: budget === '' ? undefined : Number(budget),
        judge: judge || undefined,
      });
      window.location.hash = href('experiment', experimentId);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <details className="card">
      <summary className="section-toggle">New experiment</summary>
      <form onSubmit={submit}>
        <p className="muted">
          Pick configs that differ in one thing. The first one you pick is the baseline (A). Starting the same configs,
          tasks and trial count again resumes the earlier experiment.
        </p>
        <label>
          Name <input value={name} onChange={(e) => setName(e.target.value)} required placeholder="skills on vs off" />
        </label>
        <fieldset>
          <legend>Configs</legend>
          {configs.error && <p className="error">{configs.error}</p>}
          {(configs.data ?? []).map((c) => (
            <label key={c.id} className="check">
              <input type="checkbox" checked={selected.includes(c.id)} onChange={() => setSelected(toggle(selected, c.id))} />
              {selected.includes(c.id) && <span className="badge">{String.fromCharCode(65 + selected.indexOf(c.id))}</span>}
              {configName(c)}{' '}
              <span className="muted mono">
                {c.harness} · {c.model} · {c.id}
              </span>
            </label>
          ))}
          {configs.data?.length === 0 && (
            <p className="muted">
              No configs yet. <a href={href('configs')}>Define one first.</a>
            </p>
          )}
        </fieldset>
        <fieldset>
          <legend>Tasks ({taskIds.length ? 'selected' : 'all gradable'})</legend>
          {tasks.error && <p className="error">{tasks.error}</p>}
          <div className="task-picker">
            {(tasks.data ?? []).map((t) => (
              <label key={t.id} className={`check ${!judge && t.needs_judge ? 'muted' : ''}`}>
                <input
                  type="checkbox"
                  disabled={!judge && t.needs_judge}
                  checked={taskIds.includes(t.id)}
                  onChange={() => setTaskIds(toggle(taskIds, t.id))}
                />
                <span className="mono">{t.id}</span>
                {t.needs_judge && <span className="badge">judge</span>}
              </label>
            ))}
          </div>
        </fieldset>
        <div className="row">
          <label>
            Trials per task <input type="number" min={1} max={50} value={trials} onChange={(e) => setTrials(Number(e.target.value))} />
          </label>
          <label>
            Budget (USD, blank for none)
            <input type="number" min={0.01} step={0.5} value={budget} onChange={(e) => setBudget(e.target.value)} />
          </label>
          <label>
            Concurrency <input type="number" min={1} max={32} value={concurrency} onChange={(e) => setConcurrency(Number(e.target.value))} />
          </label>
          <label>
            Judge model (for llm_judge tasks)
            <input value={judge} onChange={(e) => setJudge(e.target.value)} placeholder="anthropic/claude-sonnet-5-5" />
          </label>
        </div>
        <p className="muted">
          {tasks.data ? `${chosen.length} tasks` : 'Loading tasks…'} × {selected.length} configs × {trials} trials ={' '}
          {chosen.length * selected.length * trials} trials. The run stops starting new trials once the budget is spent.
        </p>
        {error && <p className="error">{error}</p>}
        <button disabled={busy || selected.length === 0 || !name}>{busy ? 'Starting…' : 'Run'}</button>
      </form>
    </details>
  );
}

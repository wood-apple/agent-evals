import { api } from '../api';
import { lastModelText, Timeline } from '../components/Timeline';
import { configName, finalAnswer, parseJudgeDetail, seconds, tokens, trialOutcome, usd } from '../format';
import { href } from '../router';
import type { Grade } from '../types';
import { useData } from '../useData';

export function TrialPage({ id }: { id: string }) {
  const trial = useData(() => api.trial(id), [id]);
  const t = trial.data;
  if (trial.error) return <p className="error">{trial.error}</p>;
  if (!t) return <p className="muted">Loading…</p>;
  const outcome = trialOutcome(t);
  const toolCalls = t.events.filter((e) => e.type === 'tool').length;
  const steps = t.events.filter((e) => e.type === 'model').length;
  const lastText = lastModelText(t.events);
  const answer = finalAnswer(lastText);
  return (
    <>
      <p>
        <a href={href('experiment', t.experiment_id)}>← {t.experiment_name}</a>
      </p>
      <h2>
        <span className={`badge ${outcome}`}>{outcome}</span> {t.task_id} · trial {t.trial_index}
      </h2>
      <dl className="facts">
        <dt>Config</dt>
        <dd>
          {configName(t.config)}{' '}
          <span className="muted mono">
            {t.config.harness} · {t.config.model}
          </span>
        </dd>
        <dt>Settings</dt>
        <dd className="mono">{JSON.stringify(t.config.settings)}</dd>
        <dt>Status</dt>
        <dd>
          {t.status}
          {t.failure_category && <span className="badge bad">{t.failure_category.replaceAll('_', ' ')}</span>}
        </dd>
        <dt>Score</dt>
        <dd>{t.score?.toFixed(2) ?? '—'}</dd>
        <dt>Usage</dt>
        <dd>
          {tokens(t.input_tokens)} in / {tokens(t.output_tokens)} out · {usd(t.cost_usd)} · {seconds(t.latency_ms)} ·{' '}
          {steps} model calls · {toolCalls} tool calls
        </dd>
        <dt>Task version</dt>
        <dd className="mono">{t.task_version}</dd>
        {t.error && (
          <>
            <dt>Error</dt>
            <dd className="error">{t.error}</dd>
          </>
        )}
      </dl>
      <section className="card">
        <h3>Final answer</h3>
        {answer !== null && (
          <p>
            <span className="badge">ANSWER</span> <strong className="mono">{answer}</strong>
          </p>
        )}
        {lastText ? <pre>{lastText}</pre> : <p className="muted">The agent gave no final text.</p>}
      </section>
      <section className="card">
        <h3>Grades</h3>
        {t.grades.length === 0 && <p className="muted">Not graded ({t.failure_category ?? t.status}).</p>}
        {t.grades.map((g, i) => (
          <GradeView key={i} grade={g} />
        ))}
      </section>
      <section className="card">
        <h3>Trajectory</h3>
        <Timeline events={t.events} />
      </section>
    </>
  );
}

function GradeView({ grade }: { grade: Grade }) {
  const judge = grade.grader === 'llm_judge' ? parseJudgeDetail(grade.detail) : undefined;
  return (
    <div className={`grade ${grade.passed ? 'pass' : 'fail'}`}>
      <strong>
        {grade.passed ? '✓' : '✗'} {grade.grader}
      </strong>
      {!grade.required && <span className="badge">advisory</span>}
      {judge ? (
        <>
          <span className="muted">
            {' '}
            {judge.score}/{judge.total} criteria, needs {judge.threshold}
          </span>
          <ol className="criteria">
            {judge.criteria.map((c, i) => (
              <li key={i} className={c.passed ? 'good' : 'bad'}>
                <span className="mark">{c.passed ? '✓' : '✗'}</span> <span className="reason">{c.reason}</span>
              </li>
            ))}
          </ol>
        </>
      ) : (
        <pre>{grade.detail}</pre>
      )}
    </div>
  );
}

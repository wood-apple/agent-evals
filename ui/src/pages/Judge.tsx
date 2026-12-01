import { api } from '../api';
import { pct, usd } from '../format';
import { useData } from '../useData';

export function JudgePage() {
  const reports = useData(api.judgeReports, []);
  return (
    <>
      <h2>Judge validation</h2>
      <p className="muted">
        The LLM judge is scored against hand-labelled responses in <code>judge-validation/labelled.jsonl</code>. Run{' '}
        <code>uv run evals judge-validate --judge &lt;model&gt; &gt; results/logs/judge-validate-&lt;name&gt;.txt</code> (or
        with <code>--json</code> to a <code>.json</code> file) and it shows up here.
      </p>
      {reports.error && <p className="error">{reports.error}</p>}
      {!reports.data && !reports.error && <p className="muted">Loading reports…</p>}
      {reports.data?.length === 0 && <p className="muted">No reports in results/logs yet.</p>}
      {(reports.data ?? []).length > 0 && (
        <table>
          <thead>
            <tr>
              <th>Report</th>
              <th>Agreement</th>
              <th>Cohen's κ</th>
              <th>Too strict</th>
              <th>Too lenient</th>
              <th>Judge errors</th>
              <th>Cost</th>
            </tr>
          </thead>
          <tbody>
            {(reports.data ?? []).map((r) => (
              <tr key={r.name}>
                <td>
                  <span className="mono">{r.judge ?? r.name}</span>
                  <div className="muted small">{new Date(r.modified).toLocaleString()}</div>
                </td>
                <td>
                  {pct(r.agreement, 1)} <span className="muted">of {r.labels}</span>
                </td>
                <td>{r.kappa?.toFixed(2) ?? '—'}</td>
                <td>{r.too_strict ?? '—'}</td>
                <td>{r.too_lenient ?? '—'}</td>
                <td>{r.errors ?? '—'}</td>
                <td>{usd(r.cost_usd)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {(reports.data ?? [])
        .filter((r) => r.disagreements.length > 0)
        .map((r) => (
          <details key={r.name} className="card">
            <summary>
              {r.judge ?? r.name}: {r.disagreements.length} disagreements
            </summary>
            <table>
              <tbody>
                {r.disagreements.map((d) => (
                  <tr key={d.id}>
                    <td className="mono">{d.id}</td>
                    <td>
                      <span className={`badge ${d.outcome === 'judge error' ? 'error' : 'bad'}`}>{d.outcome}</span>
                    </td>
                    <td className="small">{d.detail}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        ))}
    </>
  );
}

import { api } from '../api';
import type { GraderSpec } from '../types';
import { useData } from '../useData';

export function graderSummary(spec: GraderSpec): string {
  switch (spec.type) {
    case 'exact_match':
      return `exact_match ${JSON.stringify(spec.expected)}`;
    case 'numeric':
      return `numeric ${String(spec.expected)}${spec.tolerance ? ` ± ${String(spec.tolerance)}` : ''}`;
    case 'file_state':
      return `file_state ${(spec.checks as { path: string }[]).map((c) => c.path).join(', ')}`;
    case 'unit_tests':
      return `unit_tests ${(spec.command as string[]).join(' ')}`;
    case 'regex':
      return `regex (${(spec.patterns as string[] | undefined)?.length ?? 0} patterns)`;
    default:
      return spec.type;
  }
}

export function TasksPage() {
  const tasks = useData(api.tasks, []);
  return (
    <>
      <h2>Tasks</h2>
      {tasks.error && (
        <p className="error">
          Couldn't load tasks: {tasks.error}{' '}
          <button type="button" className="link" onClick={tasks.reload}>
            Try again
          </button>
        </p>
      )}
      {!tasks.data && !tasks.error && <p className="muted">Loading tasks…</p>}
      <table>
        <thead>
          <tr>
            <th>Task</th>
            <th>Category</th>
            <th>Graders</th>
            <th>Sessions</th>
            <th>Version</th>
          </tr>
        </thead>
        <tbody>
          {(tasks.data ?? []).map((t) => (
            <tr key={t.id}>
              <td>
                <strong className="mono">{t.id}</strong>
                <details>
                  <summary>{t.title}</summary>
                  {t.sessions.map((s, i) => (
                    <pre key={i}>{s}</pre>
                  ))}
                  {t.fixtures.length > 0 && <p className="muted mono small">fixtures: {t.fixtures.join(', ')}</p>}
                </details>
              </td>
              <td>{t.category}</td>
              <td>
                {t.graders.map((g, i) => (
                  <div key={i} className="small">
                    {g.type === 'llm_judge' ? (
                      <details>
                        <summary>
                          llm_judge <span className="badge">needs --judge</span>
                        </summary>
                        <pre>{String(g.rubric)}</pre>
                      </details>
                    ) : (
                      <span className="mono">{graderSummary(g)}</span>
                    )}
                    {g.required === false && <span className="badge">advisory</span>}
                  </div>
                ))}
              </td>
              <td>{t.sessions.length}</td>
              <td className="mono muted">{t.version}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

import { useState, type FormEvent } from 'react';
import { api } from '../api';
import { useData } from '../useData';

const SKILLS = ['acme-finance', 'acme-release-notes', 'acme-shipping', 'git-commit-style', 'qlog-format'];
const TOOLS = ['read_file', 'write_file', 'list_files', 'run_python'];
const MODELS = [
  'anthropic/claude-haiku-5-5',
  'anthropic/claude-sonnet-5-5',
  'ollama_chat/qwen3:8b',
  'groq/openai/gpt-oss-120b',
  'gemini/gemini-3.5-flash',
];

export function ConfigsPage() {
  const configs = useData(api.configs, []);
  return (
    <>
      <h2>Configs</h2>
      <p className="muted">
        A config is harness × model × settings. Its id is a hash of everything except the label, so the same settings
        always map to the same id. Configs come from <code>configs/*.json</code> and from the database (every config an
        experiment has used).
      </p>
      {configs.error && <p className="error">{configs.error}</p>}
      {!configs.data && !configs.error && <p className="muted">Loading configs…</p>}
      <table>
        <thead>
          <tr>
            <th>Label</th>
            <th>Harness</th>
            <th>Model</th>
            <th>Settings</th>
            <th>Source</th>
            <th>Id</th>
          </tr>
        </thead>
        <tbody>
          {(configs.data ?? []).map((c) => (
            <tr key={c.id}>
              <td>{c.label || <span className="muted">—</span>}</td>
              <td>{c.harness}</td>
              <td className="mono">{c.model}</td>
              <td className="mono small">{settingsSummary(c.settings)}</td>
              <td className="mono small">
                {c.file ?? 'database'}
                {c.saved_at && c.file && <span className="badge">used</span>}
              </td>
              <td className="mono muted">{c.id}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <ConfigForm onSaved={configs.reload} />
    </>
  );
}

export function settingsSummary(settings: Record<string, unknown>): string {
  return Object.entries(settings)
    .filter(([, value]) => value !== null && !(Array.isArray(value) && value.length === 0))
    .map(([key, value]) => `${key}=${Array.isArray(value) ? value.join(',') : String(value)}`)
    .join(' ');
}

function ConfigForm({ onSaved }: { onSaved: () => void }) {
  const [label, setLabel] = useState('');
  const [name, setName] = useState('');
  const [harness, setHarness] = useState('baseline');
  const [model, setModel] = useState(MODELS[0]);
  const [temperature, setTemperature] = useState(1);
  const [maxSteps, setMaxSteps] = useState(10);
  const [maxTokens, setMaxTokens] = useState(4000);
  const [memory, setMemory] = useState(false);
  const [thinking, setThinking] = useState('default');
  const [skills, setSkills] = useState<string[]>([]);
  const [tools, setTools] = useState<string[]>(TOOLS);
  const [message, setMessage] = useState<{ text: string; error?: boolean }>();
  const toggle = (list: string[], value: string) =>
    list.includes(value) ? list.filter((x) => x !== value) : [...list, value];
  const baseline = harness === 'baseline';

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    try {
      const saved = await api.createConfig({
        label,
        name: name || undefined,
        harness,
        model,
        settings: {
          temperature,
          max_steps: maxSteps,
          max_tokens: maxTokens,
          memory,
          ...(baseline ? { skills, tools } : {}),
          ...(thinking === 'default' ? {} : { thinking: thinking === 'on' }),
        },
      });
      setMessage({ text: `Saved ${saved.id} to configs/${saved.file}` });
      onSaved();
    } catch (e) {
      setMessage({ text: (e as Error).message, error: true });
    }
  };

  return (
    <details className="card">
      <summary className="section-toggle">Define a config</summary>
      <form onSubmit={submit}>
        <div className="row">
          <label>
            Label <input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="haiku, memory, skills" />
          </label>
          <label>
            File name (optional) <input value={name} onChange={(e) => setName(e.target.value)} placeholder="from the label" />
          </label>
        </div>
        <div className="row">
          <label>
            Harness
            <select value={harness} onChange={(e) => setHarness(e.target.value)}>
              <option value="baseline">baseline (tool-calling loop)</option>
              <option value="hermes">hermes (Hermes Agent CLI)</option>
            </select>
          </label>
          <label>
            Model (LiteLLM string)
            <input value={model} onChange={(e) => setModel(e.target.value)} list="models" />
            <datalist id="models">
              {MODELS.map((m) => (
                <option key={m} value={m} />
              ))}
            </datalist>
          </label>
        </div>
        <div className="row">
          <label>
            Temperature{' '}
            <input type="number" step={0.1} min={0} max={2} value={temperature} onChange={(e) => setTemperature(Number(e.target.value))} />
          </label>
          <label>
            Max steps per session{' '}
            <input type="number" min={1} value={maxSteps} onChange={(e) => setMaxSteps(Number(e.target.value))} />
          </label>
          <label>
            Max tokens per reply{' '}
            <input type="number" min={256} step={256} value={maxTokens} onChange={(e) => setMaxTokens(Number(e.target.value))} />
          </label>
          <label>
            Thinking
            <select value={thinking} onChange={(e) => setThinking(e.target.value)}>
              <option value="default">model default</option>
              <option value="off">off</option>
              <option value="on">on</option>
            </select>
          </label>
        </div>
        <label className="check">
          <input type="checkbox" checked={memory} onChange={(e) => setMemory(e.target.checked)} /> Memory (carries context
          across the sessions of one trial)
        </label>
        {baseline ? (
          <div className="row">
            <fieldset>
              <legend>Tools</legend>
              {TOOLS.map((t) => (
                <label key={t} className="check">
                  <input type="checkbox" checked={tools.includes(t)} onChange={() => setTools(toggle(tools, t))} />
                  <code>{t}</code>
                </label>
              ))}
            </fieldset>
            <fieldset>
              <legend>Skills</legend>
              {SKILLS.map((s) => (
                <label key={s} className="check">
                  <input type="checkbox" checked={skills.includes(s)} onChange={() => setSkills(toggle(skills, s))} />
                  {s}
                </label>
              ))}
            </fieldset>
          </div>
        ) : (
          <p className="muted">Hermes brings its own file and terminal tools; memory turns on its memory toolsets.</p>
        )}
        <button>Save config</button>
        {message && <p className={message.error ? 'error' : 'muted'}>{message.text}</p>}
      </form>
    </details>
  );
}

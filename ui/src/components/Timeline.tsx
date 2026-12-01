import type { ReactNode } from 'react';
import { tokens, usd } from '../format';
import type { TraceEvent } from '../types';

function Text({ value }: { value: unknown }) {
  return <pre>{typeof value === 'string' ? value : JSON.stringify(value, null, 2)}</pre>;
}

function Collapsible({ title, children, open = false }: { title: string; children: ReactNode; open?: boolean }) {
  return (
    <details open={open}>
      <summary>{title}</summary>
      {children}
    </details>
  );
}

interface ToolCall {
  id: string;
  name: string;
  arguments: unknown;
}

function toolResultFailed(result: unknown): boolean {
  if (typeof result !== 'string') return false;
  if (/^(error|Error)\b/.test(result)) return true;
  try {
    const parsed = JSON.parse(result);
    return Boolean(parsed?.error) || (typeof parsed?.exit_code === 'number' && parsed.exit_code !== 0);
  } catch {
    return false;
  }
}

function ModelEvent({ event }: { event: TraceEvent }) {
  const calls = (event.tool_calls as ToolCall[] | undefined) ?? [];
  const usage =
    event.input_tokens !== undefined
      ? ` · ${tokens(Number(event.input_tokens))} in / ${tokens(Number(event.output_tokens))} out`
      : '';
  const cost = typeof event.cost === 'number' ? ` · ${usd(event.cost)}` : '';
  const stop = event.stop_reason && event.stop_reason !== 'tool_calls' ? ` · stop: ${String(event.stop_reason)}` : '';
  return (
    <div className="bubble assistant">
      <span className="who">
        model{usage}
        {cost}
        {stop}
      </span>
      {typeof event.reasoning === 'string' && event.reasoning && (
        <Collapsible title="Reasoning">
          <Text value={event.reasoning} />
        </Collapsible>
      )}
      {typeof event.text === 'string' && event.text && <Text value={event.text} />}
      {calls.map((call, i) => (
        <div key={call.id ?? i} className="tool-call">
          <span className="badge">tool call</span> <code>{call.name}</code>
          <Text value={call.arguments} />
        </div>
      ))}
    </div>
  );
}

function ToolEvent({ event }: { event: TraceEvent }) {
  const result = event.result;
  const length = typeof result === 'string' ? result.length : JSON.stringify(result ?? '').length;
  const failed = toolResultFailed(result);
  return (
    <div className={`bubble tool ${failed ? 'has-error' : ''}`}>
      <span className="who">
        tool result · <code>{String(event.name)}</code>
      </span>
      <Collapsible title={`${length} characters`} open={failed || length < 400}>
        <Text value={result} />
      </Collapsible>
    </div>
  );
}

function HermesUsage({ event }: { event: TraceEvent }) {
  const cost = typeof event.estimated_cost_usd === 'number' ? usd(event.estimated_cost_usd) : '—';
  return (
    <div className={`bubble usage ${event.completed === false ? 'has-error' : ''}`}>
      <span className="who">
        hermes session {Number(event.index) + 1} · {tokens(Number(event.input_tokens))} in /{' '}
        {tokens(Number(event.output_tokens))} out · {String(event.api_calls ?? '?')} API calls · {cost}
        {event.turn_exit_reason ? ` · ${String(event.turn_exit_reason)}` : ''}
      </span>
      <Collapsible title="Usage report">
        <Text value={event} />
      </Collapsible>
    </div>
  );
}

function EventView({ event }: { event: TraceEvent }) {
  switch (event.type) {
    case 'session':
      return (
        <>
          <h4>Session {Number(event.index) + 1}</h4>
          <div className="bubble user">
            <span className="who">user</span>
            <Text value={event.prompt} />
          </div>
        </>
      );
    case 'model':
      return <ModelEvent event={event} />;
    case 'tool':
      return <ToolEvent event={event} />;
    case 'hermes_usage':
      return <HermesUsage event={event} />;
    default:
      return (
        <div className="bubble">
          <span className="who">{event.type}</span>
          <Text value={event} />
        </div>
      );
  }
}

export function Timeline({ events }: { events: TraceEvent[] }) {
  if (events.length === 0) return <p className="muted">No events recorded.</p>;
  let step = 0;
  return (
    <ol className="timeline">
      {events.map((event, i) => {
        if (event.type === 'session') step = 0;
        if (event.type === 'model') step += 1;
        return (
          <li key={i} className="event">
            <span className="step">{event.type === 'model' ? `#${step}` : ''}</span>
            <div className="body">
              <EventView event={event} />
            </div>
          </li>
        );
      })}
    </ol>
  );
}

export function lastModelText(events: TraceEvent[]): string | null {
  for (let i = events.length - 1; i >= 0; i--) {
    const event = events[i];
    if (event.type === 'model' && typeof event.text === 'string' && event.text) return event.text;
  }
  return null;
}

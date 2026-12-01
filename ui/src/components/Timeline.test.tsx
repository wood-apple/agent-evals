import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { lastModelText, Timeline } from './Timeline';

const events = [
  { type: 'session', index: 0, prompt: 'Sort the names' },
  {
    type: 'model',
    text: null,
    reasoning: 'Need to read first',
    tool_calls: [{ id: 'c1', name: 'read_file', arguments: { path: 'names.txt' } }],
    stop_reason: 'tool_calls',
    input_tokens: 1200,
    output_tokens: 40,
    cost: 0.0021,
  },
  { type: 'tool', name: 'read_file', arguments: { path: 'names.txt' }, result: 'error: no such file' },
  { type: 'model', text: 'Done.\nANSWER: 3', reasoning: null, tool_calls: [] },
  { type: 'hermes_usage', index: 0, input_tokens: 23056, output_tokens: 1032, api_calls: 4, completed: true },
];

describe('Timeline', () => {
  it('renders each kind of trace event', () => {
    const { container } = render(<Timeline events={events} />);
    expect(screen.getByText('Session 1')).toBeTruthy();
    expect(screen.getByText('Sort the names')).toBeTruthy();
    expect(screen.getByText('read_file', { selector: '.tool-call code' })).toBeTruthy();
    expect(screen.getByText(/1\.2k in \/ 40 out · \$0\.0021/)).toBeTruthy();
    expect(container.querySelector('.bubble.tool.has-error')).toBeTruthy();
    expect(screen.getByText(/hermes session 1 · 23\.1k in \/ 1\.0k out · 4 API calls/)).toBeTruthy();
    expect([...container.querySelectorAll('.step')].map((s) => s.textContent).filter(Boolean)).toEqual(['#1', '#2']);
  });

  it('finds the last model text', () => {
    expect(lastModelText(events)).toBe('Done.\nANSWER: 3');
    expect(lastModelText([])).toBeNull();
  });
});

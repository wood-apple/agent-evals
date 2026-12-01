#!/usr/bin/env node
const [command, ...args] = process.argv.slice(2);
const print = (value) => console.log(JSON.stringify(value));

if (command === 'tasks') {
  print([{ id: 't1', title: 'Task one', category: 'c', graders: [{ type: 'exact_match' }] }]);
} else if (command === 'configs') {
  print([{ id: 'A', label: 'model a', file: 'a.json' }]);
} else if (command === 'add-config') {
  const config = JSON.parse(args[0]);
  if (config.harness === 'magic') {
    console.error('invalid config: harness must be one of baseline, hermes');
    process.exit(1);
  }
  print({ id: 'cfg-new', ...config, file: args.includes('--name') ? `${args.at(-1)}.json` : 'new.json' });
} else if (command === 'compare') {
  print({ experiment_id: args[0], comparisons: [{ verdict: 'no clear difference', args }] });
} else if (command === 'export') {
  process.stdout.write(args.includes('csv') ? 'trial_id,passed\ntr1,True\n' : '[{"trial_id": "tr1"}]');
} else if (command === 'run') {
  if (args.includes('bad-task')) {
    console.error('unknown tasks: bad-task');
    process.exit(1);
  }
  console.error(`starting exp-new with ${args.join(' ')}`);
  print({ event: 'start', experiment_id: 'exp-new', planned: 2, resumed: false });
  setTimeout(() => print({ event: 'done' }), 300);
} else {
  console.error(`unknown command ${command}`);
  process.exit(2);
}

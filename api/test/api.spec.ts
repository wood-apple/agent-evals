import { INestApplication } from '@nestjs/common';
import assert from 'node:assert/strict';
import { after, before, describe, it } from 'node:test';
import { Test } from '@nestjs/testing';
import { mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import * as path from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import request from 'supertest';
import { AppModule } from '../src/app.module';
import { DbService } from '../src/db.service';
import { fromText } from '../src/judge-reports';
import { WorkerService } from '../src/worker.service';

const schema = readFileSync(path.join(__dirname, '../../../worker/evals/schema.sql'), 'utf8');

function seed(dbPath: string) {
  const db = new DatabaseSync(dbPath);
  db.exec(schema);
  db.prepare(`insert into configs values ('A', 'baseline', 'm/a', '{"memory": false}', 'model a', 'now')`).run();
  db.prepare(`insert into configs values ('B', 'hermes', 'm/b', '{"memory": true}', 'model b', 'now')`).run();
  db.prepare(
    `insert into experiments values ('exp1', 'demo', '["t1","t2"]', '["A","B"]', 3, 0, 'running', '2026-11-30T10:00:00Z')`,
  ).run();
  const trial = db.prepare(
    `insert into trials (id, experiment_id, task_id, task_version, config_id, trial_index, status,
       passed, score, input_tokens, output_tokens, cost_usd, latency_ms, failure_category, finished_at)
     values (?, 'exp1', ?, 'v', ?, ?, ?, ?, ?, 100, 10, ?, ?, ?, ?)`,
  );
  trial.run('tr1', 't1', 'A', 0, 'ok', 1, 1.0, 0.01, 1000, null, '2026-11-30T10:01:00Z');
  trial.run('tr2', 't1', 'A', 1, 'ok', 0, 0.0, 0.03, 3000, 'wrong_answer', '2026-11-30T10:02:00Z');
  trial.run('tr3', 't1', 'B', 0, 'error', null, null, 0, 0, 'provider', '2026-11-30T10:03:00Z');
  db.prepare(
    `insert into traces values ('tr1', '[{"type": "session", "index": 0, "prompt": "hi"}]',
       '[{"grader": "exact_match", "passed": true, "required": true, "detail": "ok"}]')`,
  ).run();
  db.close();
}

describe('API', () => {
  let app: INestApplication;
  const server = () => app.getHttpServer();

  before(async () => {
    const dir = mkdtempSync(path.join(tmpdir(), 'api-'));
    const dbPath = path.join(dir, 'evals.db');
    seed(dbPath);
    const worker = new WorkerService(['node', path.join(__dirname, '../../test/fake-worker.js')], path.join(dir, 'runs'), dbPath);
    const moduleRef = await Test.createTestingModule({ imports: [AppModule] })
      .overrideProvider(DbService)
      .useValue(new DbService(dbPath))
      .overrideProvider(WorkerService)
      .useValue(worker)
      .compile();
    app = moduleRef.createNestApplication();
    app.setGlobalPrefix('api');
    await app.init();
  });

  after(() => app.close());

  it('lists experiments with progress', async () => {
    const res = await request(server()).get('/api/experiments').expect(200);
    assert.equal(res.body.length, 1);
    const [experiment] = res.body;
    assert.deepEqual(
      [experiment.id, experiment.planned, experiment.finished, experiment.errors, experiment.passed_trials],
      ['exp1', 12, 3, 1, 1],
    );
    assert.deepEqual(experiment.task_ids, ['t1', 't2']);
    assert.equal(experiment.running, false);
    assert.equal(experiment.last_finished_at, '2026-11-30T10:03:00Z');
  });

  it('returns an experiment with summaries and a task grid', async () => {
    const res = await request(server()).get('/api/experiments/exp1').expect(200);
    assert.deepEqual(res.body.configs.map((c: { label: string }) => c.label), ['model a', 'model b']);
    const [a, b] = res.body.summaries;
    assert.deepEqual([a.trials, a.passed, a.pass_rate, a.mean_latency_ms], [2, 1, 0.5, 2000]);
    assert.equal(a.total_cost_usd, 0.04);
    assert.deepEqual(a.failure_categories, { wrong_answer: 1 });
    assert.deepEqual([b.errors, b.pass_rate], [1, null]);
    assert.deepEqual(res.body.tasks[0], {
      task_id: 't1',
      by_config: { A: { passed: 1, failed: 1, errors: 0 }, B: { passed: 0, failed: 0, errors: 1 } },
    });
    assert.deepEqual(res.body.tasks[1].by_config.A, { passed: 0, failed: 0, errors: 0 });
    assert.equal(res.body.trials[0].passed, true);
  });

  it('returns a trial with its trace and config', async () => {
    const res = await request(server()).get('/api/trials/tr1').expect(200);
    assert.deepEqual(res.body.events, [{ type: 'session', index: 0, prompt: 'hi' }]);
    assert.equal(res.body.grades[0].grader, 'exact_match');
    assert.deepEqual(res.body.config.settings, { memory: false });
    assert.equal(res.body.experiment_name, 'demo');
  });

  it('returns an empty trace for trials that never ran', async () => {
    const res = await request(server()).get('/api/trials/tr3').expect(200);
    assert.deepEqual([res.body.events, res.body.grades], [[], []]);
  });

  it('404s on unknown ids', async () => {
    await request(server()).get('/api/trials/nope').expect(404);
    await request(server()).get('/api/experiments/nope').expect(404);
    await request(server()).get('/api/experiments/nope/compare').expect(404);
    await request(server()).get('/api/experiments/nope/export').expect(404);
  });

  it('passes comparison through to the worker', async () => {
    const res = await request(server()).get('/api/experiments/exp1/compare?a=B&b=A').expect(200);
    const [comparison] = res.body.comparisons;
    assert.deepEqual(comparison.args.slice(0, 2), ['exp1', '--json']);
    assert.deepEqual(comparison.args.slice(-4), ['--a', 'B', '--b', 'A']);
  });

  it('exports through the worker', async () => {
    const csv = await request(server()).get('/api/experiments/exp1/export?format=csv').expect(200);
    assert.match(csv.headers['content-disposition'], /exp1\.csv/);
    assert.equal(csv.text, 'trial_id,passed\ntr1,True\n');
    await request(server()).get('/api/experiments/exp1/export?format=xml').expect(400);
  });

  it('lists tasks and configs from the worker', async () => {
    const tasks = await request(server()).get('/api/tasks').expect(200);
    assert.equal(tasks.body[0].id, 't1');
    const configs = await request(server()).get('/api/configs').expect(200);
    assert.equal(configs.body[0].file, 'a.json');
  });

  it('creates configs through the worker and reports its errors', async () => {
    const bad = await request(server()).post('/api/configs').send({ harness: 'magic', model: 'x/y' }).expect(400);
    assert.match(bad.body.message, /harness must be one of/);
    const res = await request(server())
      .post('/api/configs')
      .send({ harness: 'hermes', model: 'anthropic/x', label: 'h', settings: { memory: true }, name: 'mine' })
      .expect(201);
    assert.deepEqual([res.body.id, res.body.harness, res.body.file], ['cfg-new', 'hermes', 'mine.json']);
    assert.equal(res.body.name, undefined);
  });

  it('validates run requests', async () => {
    const post = (body: object) => request(server()).post('/api/experiments').send(body);
    await post({ name: '', configIds: ['A'] }).expect(400);
    await post({ name: 'x', configIds: [] }).expect(400);
    await post({ name: 'x', configIds: ['A', 'A'] }).expect(400);
    await post({ name: 'x', configIds: ['A'], trials: 0 }).expect(400);
    await post({ name: 'x', configIds: ['A'], budgetUsd: -1 }).expect(400);
    const res = await post({ name: 'x', configIds: ['A'], taskIds: ['bad-task'] }).expect(400);
    assert.match(res.body.message, /unknown tasks: bad-task/);
  });

  it('starts a run, tracks it and logs the worker output', async () => {
    const res = await request(server())
      .post('/api/experiments')
      .send({ name: 'new', configIds: ['A', 'B'], taskIds: ['t1'], trials: 2, budgetUsd: 1, judge: 'groq/j' })
      .expect(201);
    assert.deepEqual([res.body.experimentId, res.body.planned], ['exp-new', 2]);
    const log = await request(server()).get('/api/experiments/exp-new/log').expect(200);
    assert.equal(log.body.running, true);
    assert.match(log.body.log, /--events --db \S+evals\.db --name new --trials 2 --concurrency 4 --config A --config B --budget 1 --tasks t1 --judge groq\/j/);
  });

  it('parses judge validation reports', () => {
    const text = [
      'decline-03       too lenient  4/5, need 4. 1. FAIL: No subject line.',
      '',
      'agreement 75.0% on 32 labels  kappa 0.53',
      'too strict 0 · too lenient 8 · judge errors 0 · $0.0012',
    ].join('\n');
    const report = fromText('judge-validate-x.txt', 'now', text);
    assert.deepEqual(
      [report?.agreement, report?.labels, report?.kappa, report?.too_lenient, report?.cost_usd],
      [0.75, 32, 0.53, 8, 0.0012],
    );
    assert.deepEqual(report?.disagreements, [
      { id: 'decline-03', outcome: 'too lenient', detail: '4/5, need 4. 1. FAIL: No subject line.' },
    ]);
    assert.equal(fromText('other', 'now', 'no summary here'), undefined);
  });
});

import { BadRequestException, Body, Controller, Get, Param, Post, Query, Res } from '@nestjs/common';
import type { Response } from 'express';
import { existsSync, readFileSync } from 'node:fs';
import { DbService, Row } from './db.service';
import { judgeReports } from './judge-reports';
import { settings } from './settings';
import { summarize, taskGrid } from './summary';
import { RunRequest, WorkerService } from './worker.service';

@Controller('tasks')
export class TasksController {
  private cache?: Promise<unknown[]>;

  constructor(private readonly worker: WorkerService) {}

  @Get()
  list() {
    this.cache ??= this.worker.json<unknown[]>('tasks', '--json').catch((error) => {
      this.cache = undefined;
      throw error;
    });
    return this.cache;
  }
}

@Controller('configs')
export class ConfigsController {
  constructor(private readonly worker: WorkerService) {}

  @Get()
  list() {
    return this.worker.json('configs', '--json', '--db', settings.dbPath);
  }

  @Post()
  create(@Body() body: Record<string, unknown>) {
    const { name, ...config } = body;
    return this.worker.json(
      'add-config',
      JSON.stringify(config),
      ...(typeof name === 'string' && name ? ['--name', name] : []),
    );
  }
}

@Controller('experiments')
export class ExperimentsController {
  constructor(
    private readonly db: DbService,
    private readonly worker: WorkerService,
  ) {}

  @Get()
  list() {
    return this.db
      .all(
        `select e.*, count(t.id) as finished,
                coalesce(sum(t.status = 'error'), 0) as errors,
                coalesce(sum(t.passed), 0) as passed_trials,
                coalesce(sum(t.cost_usd), 0) as cost_usd,
                max(t.finished_at) as last_finished_at
         from experiments e left join trials t on t.experiment_id = e.id
         group by e.id order by e.created_at desc`,
      )
      .map((e) => this.withRunState(e));
  }

  @Get(':id')
  get(@Param('id') id: string) {
    const experiment = this.withRunState(this.db.one('select * from experiments where id = ?', id));
    const configIds = experiment.config_ids as string[];
    const taskIds = experiment.task_ids as string[];
    const configs = configIds.map((configId) => this.db.one('select * from configs where id = ?', configId));
    const trials = this.db.all(
      `select * from trials where experiment_id = ? order by task_id, trial_index, config_id`,
      id,
    );
    return {
      ...experiment,
      finished: trials.length,
      last_finished_at: trials.map((t) => String(t.finished_at)).sort().at(-1) ?? null,
      configs,
      summaries: configIds.map((configId) => summarize(configId, trials)),
      tasks: taskGrid(taskIds, configIds, trials),
      trials,
    };
  }

  @Get(':id/compare')
  compare(@Param('id') id: string, @Query('a') a?: string, @Query('b') b?: string) {
    this.db.one('select id from experiments where id = ?', id);
    const args = ['compare', id, '--json', '--db', settings.dbPath];
    if (a) args.push('--a', a);
    if (b) args.push('--b', b);
    return this.worker.json(...args);
  }

  @Get(':id/log')
  log(@Param('id') id: string) {
    const file = this.worker.logFile(id);
    const text = existsSync(file) ? readFileSync(file, 'utf8') : '';
    return { running: Boolean(this.worker.isRunning(id)), log: text.split('\n').slice(-300).join('\n') };
  }

  @Get(':id/export')
  async export(@Param('id') id: string, @Query('format') format = 'json', @Res() res: Response) {
    if (!['json', 'csv'].includes(format)) throw new BadRequestException('format must be json or csv');
    this.db.one('select id from experiments where id = ?', id);
    const body = await this.worker.exec('export', id, '--format', format, '--db', settings.dbPath);
    res.attachment(`${id}.${format}`).type(format).send(body);
  }

  @Post()
  create(@Body() body: Record<string, unknown>) {
    return this.worker.start(parseRunRequest(body));
  }

  private withRunState(experiment: Row): Row {
    const planned =
      (experiment.task_ids as string[]).length * (experiment.config_ids as string[]).length * Number(experiment.n_trials);
    return { ...experiment, planned, running: Boolean(this.worker.isRunning(String(experiment.id))) };
  }
}

export function parseRunRequest(body: Record<string, unknown>): RunRequest {
  const strings = (value: unknown) => (Array.isArray(value) ? value.map(String).filter(Boolean) : []);
  const request: RunRequest = {
    name: String(body.name ?? '').trim(),
    configIds: strings(body.configIds),
    taskIds: strings(body.taskIds),
    trials: Number(body.trials ?? 1),
    concurrency: Number(body.concurrency ?? 4),
    budgetUsd: body.budgetUsd === undefined || body.budgetUsd === null || body.budgetUsd === '' ? undefined : Number(body.budgetUsd),
    judge: typeof body.judge === 'string' && body.judge.trim() ? body.judge.trim() : undefined,
  };
  if (!request.name) throw new BadRequestException('name is required');
  if (request.configIds.length < 1) throw new BadRequestException('pick at least one config');
  if (new Set(request.configIds).size < request.configIds.length) throw new BadRequestException('configs must differ');
  if (!Number.isInteger(request.trials) || request.trials < 1 || request.trials > 50) {
    throw new BadRequestException('trials must be between 1 and 50');
  }
  if (!Number.isInteger(request.concurrency) || request.concurrency < 1 || request.concurrency > 32) {
    throw new BadRequestException('concurrency must be between 1 and 32');
  }
  if (request.budgetUsd !== undefined && !(request.budgetUsd > 0)) {
    throw new BadRequestException('budgetUsd must be positive');
  }
  return request;
}

@Controller('trials')
export class TrialsController {
  constructor(private readonly db: DbService) {}

  @Get(':id')
  get(@Param('id') id: string) {
    const trial = this.db.one('select * from trials where id = ?', id);
    const trace = this.db.all('select events, grades from traces where trial_id = ?', id)[0] ?? {
      events: [],
      grades: [],
    };
    const config = this.db.one('select * from configs where id = ?', String(trial.config_id));
    const experiment = this.db.one('select id, name from experiments where id = ?', String(trial.experiment_id));
    return { ...trial, ...trace, config, experiment_name: experiment.name };
  }
}

@Controller('judge')
export class JudgeController {
  @Get()
  list() {
    return judgeReports(settings.judgeReportsDir);
  }
}

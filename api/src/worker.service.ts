import { BadRequestException, ConflictException, Logger, OnModuleDestroy } from '@nestjs/common';
import { ChildProcess, execFile, spawn } from 'node:child_process';
import { createWriteStream, mkdirSync, WriteStream } from 'node:fs';
import * as path from 'node:path';
import { createInterface } from 'node:readline';
import { promisify } from 'node:util';

const exec = promisify(execFile);
const MAX_OUTPUT = 256 * 1024 * 1024;

export interface RunRequest {
  name: string;
  configIds: string[];
  taskIds?: string[];
  trials: number;
  budgetUsd?: number;
  concurrency: number;
  judge?: string;
}

export interface RunningExperiment {
  experimentId: string;
  pid: number;
  startedAt: string;
  planned: number;
  resumed: boolean;
  log: string;
}

interface WorkerEvent {
  event?: string;
  experiment_id?: string;
  planned?: number;
  resumed?: boolean;
}

export class WorkerService implements OnModuleDestroy {
  private readonly logger = new Logger(WorkerService.name);
  private readonly running = new Map<string, RunningExperiment>();
  private readonly children = new Set<ChildProcess>();

  constructor(
    private readonly command: string[],
    private readonly runsDir: string,
    private readonly dbPath: string,
  ) {}

  async json<T>(...args: string[]): Promise<T> {
    return JSON.parse(await this.exec(...args)) as T;
  }

  async exec(...args: string[]): Promise<string> {
    const [bin, ...base] = this.command;
    try {
      const { stdout } = await exec(bin, [...base, ...args], { maxBuffer: MAX_OUTPUT });
      return stdout;
    } catch (error) {
      const stderr = (error as { stderr?: string }).stderr || String(error);
      throw new BadRequestException(lastLines(stderr));
    }
  }

  logFile(experimentId: string): string {
    return path.join(this.runsDir, `${path.basename(experimentId)}.log`);
  }

  isRunning(experimentId: string): RunningExperiment | undefined {
    return this.running.get(experimentId);
  }

  start(request: RunRequest): Promise<RunningExperiment> {
    const [bin, ...base] = this.command;
    const args = [
      ...base,
      'run',
      '--events',
      '--db', this.dbPath,
      '--name', request.name,
      '--trials', String(request.trials),
      '--concurrency', String(request.concurrency),
      ...request.configIds.flatMap((id) => ['--config', id]),
      ...(request.budgetUsd !== undefined ? ['--budget', String(request.budgetUsd)] : []),
      ...(request.taskIds?.length ? ['--tasks', request.taskIds.join(',')] : []),
      ...(request.judge ? ['--judge', request.judge] : []),
    ];
    mkdirSync(this.runsDir, { recursive: true });
    const child = spawn(bin, args, { stdio: ['ignore', 'pipe', 'pipe'] });
    this.children.add(child);
    const startedAt = new Date().toISOString();
    const early: string[] = [];
    let log: WriteStream | undefined;
    const write = (text: string) => (log ? log.write(text) : early.push(text));
    child.stderr.on('data', (chunk: Buffer) => write(chunk.toString()));

    return new Promise((resolve, reject) => {
      let started: RunningExperiment | undefined;
      createInterface({ input: child.stdout }).on('line', (line) => {
        const event = parse(line);
        if (!event) {
          write(`${line}\n`);
        } else if (event.event === 'start' && !started && event.experiment_id) {
          if (this.running.has(event.experiment_id)) {
            child.kill();
            reject(new ConflictException(`experiment ${event.experiment_id} is already running`));
            return;
          }
          const file = this.logFile(event.experiment_id);
          log = createWriteStream(file, { flags: 'a' });
          log.write(`--- ${startedAt} ${request.name}\n${early.join('')}`);
          started = {
            experimentId: event.experiment_id,
            pid: child.pid ?? -1,
            startedAt,
            planned: event.planned ?? 0,
            resumed: Boolean(event.resumed),
            log: file,
          };
          this.running.set(started.experimentId, started);
          resolve(started);
        }
      });
      child.on('error', reject);
      child.on('exit', (code) => {
        this.children.delete(child);
        if (started) {
          this.running.delete(started.experimentId);
          log?.end(`--- worker exited with code ${code}\n`);
          this.logger.log(`experiment ${started.experimentId} finished with exit code ${code}`);
        } else {
          reject(new BadRequestException(lastLines(early.join('')) || `worker exited with code ${code}`));
        }
      });
    });
  }

  onModuleDestroy() {
    for (const child of this.children) child.kill();
  }
}

function lastLines(text: string, n = 3): string {
  return text.trim().split('\n').slice(-n).join('\n');
}

function parse(line: string): WorkerEvent | undefined {
  if (!line.startsWith('{')) return undefined;
  try {
    return JSON.parse(line) as WorkerEvent;
  } catch {
    return undefined;
  }
}

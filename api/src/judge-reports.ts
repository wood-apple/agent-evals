import { readdirSync, readFileSync, statSync } from 'node:fs';
import * as path from 'node:path';

export interface Disagreement {
  id: string;
  outcome: string;
  detail: string;
}

export interface JudgeReport {
  name: string;
  modified: string;
  judge: string | null;
  labels: number | null;
  agreement: number | null;
  kappa: number | null;
  too_strict: number | null;
  too_lenient: number | null;
  errors: number | null;
  cost_usd: number | null;
  disagreements: Disagreement[];
}

const REPORT = /^judge-validat(e|ion)-.+\.(txt|json)$/;
const DISAGREEMENT = /^(\S+)\s+(too strict|too lenient|judge error)\s+(.*)$/;
const AGREEMENT = /agreement ([\d.]+)% on (\d+) labels\s+kappa (-?[\d.]+|nan)/;
const COUNTS = /too strict (\d+) · too lenient (\d+) · judge errors (\d+) · \$([\d.]+)/;

export function judgeReports(dir: string): JudgeReport[] {
  let names: string[];
  try {
    names = readdirSync(dir).filter((name) => REPORT.test(name));
  } catch {
    return [];
  }
  return names
    .map((name) => {
      const file = path.join(dir, name);
      const text = readFileSync(file, 'utf8');
      const modified = statSync(file).mtime.toISOString();
      return name.endsWith('.json') ? fromJson(name, modified, text) : fromText(name, modified, text);
    })
    .filter((report): report is JudgeReport => report !== undefined)
    .sort((a, b) => b.modified.localeCompare(a.modified));
}

export function fromText(name: string, modified: string, text: string): JudgeReport | undefined {
  const lines = text.split('\n');
  const agreement = lines.map((line) => AGREEMENT.exec(line)).find(Boolean);
  if (!agreement) return undefined;
  const counts = lines.map((line) => COUNTS.exec(line)).find(Boolean);
  return {
    name,
    modified,
    judge: null,
    labels: Number(agreement[2]),
    agreement: Number(agreement[1]) / 100,
    kappa: agreement[3] === 'nan' ? null : Number(agreement[3]),
    too_strict: counts ? Number(counts[1]) : null,
    too_lenient: counts ? Number(counts[2]) : null,
    errors: counts ? Number(counts[3]) : null,
    cost_usd: counts ? Number(counts[4]) : null,
    disagreements: lines
      .map((line) => DISAGREEMENT.exec(line))
      .filter((match): match is RegExpExecArray => match !== null)
      .map(([, id, outcome, detail]) => ({ id, outcome, detail })),
  };
}

interface JsonVerdict {
  id: string;
  expected: boolean;
  passed: boolean | null;
  detail: string;
}

function fromJson(name: string, modified: string, text: string): JudgeReport | undefined {
  let data: Record<string, unknown>;
  try {
    data = JSON.parse(text);
  } catch {
    return undefined;
  }
  if (typeof data.agreement !== 'number' || !Array.isArray(data.verdicts)) return undefined;
  const verdicts = data.verdicts as JsonVerdict[];
  return {
    name,
    modified,
    judge: typeof data.judge === 'string' ? data.judge : null,
    labels: verdicts.length,
    agreement: data.agreement,
    kappa: typeof data.kappa === 'number' ? data.kappa : null,
    too_strict: Number(data.too_strict),
    too_lenient: Number(data.too_lenient),
    errors: Number(data.errors),
    cost_usd: Number(data.cost_usd),
    disagreements: verdicts
      .filter((v) => v.passed !== v.expected)
      .map((v) => ({
        id: v.id,
        outcome: v.passed === null ? 'judge error' : v.passed ? 'too lenient' : 'too strict',
        detail: v.detail,
      })),
  };
}

#!/usr/bin/env node
/**
 * Ordo v2 Architecture & Anti-Patch Ratchet Check (zero external dependencies).
 *
 * Usage:
 *   node scripts/arch-check.mjs [--base HEAD] [--strict] [--top 12]
 *
 * Checks:
 *   1. Ratchet rule: new source files must be <= 600 lines; existing files > 600 lines must not grow vs --base.
 *   2. Security hygiene: no .env/secret files staged; no v-html / innerHTML in frontend/src.
 *   3. Hotspot visibility: prints current largest source files (> 600 lines) to track modularization progress.
 */

import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';

const MAX_NEW_FILE_LINES = 600;
const SOURCE_ROOTS = [
  'backend-java/src/main',
  'agent-python/app',
  'frontend/src',
  'render-worker-node',
];
const SOURCE_EXTS = new Set(['.java', '.py', '.vue', '.js', '.mjs', '.ts']);
const IGNORE_DIRS = new Set([
  'node_modules',
  'dist',
  'target',
  '.venv',
  '__pycache__',
  '.git',
  'temp',
]);

const args = process.argv.slice(2);
const strict = args.includes('--strict');
const baseIdx = args.indexOf('--base');
const baseRef = baseIdx >= 0 && args[baseIdx + 1] ? args[baseIdx + 1] : 'HEAD';
const topIdx = args.indexOf('--top');
const topN = topIdx >= 0 && Number(args[topIdx + 1]) > 0 ? Number(args[topIdx + 1]) : 12;
const repoRoot = process.cwd();

function runGit(gitArgs, { allowFailure = false } = {}) {
  try {
    return execFileSync('git', gitArgs, {
      cwd: repoRoot,
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'pipe'],
    }).trimEnd();
  } catch (err) {
    if (allowFailure) return '';
    throw err;
  }
}

function countLines(text) {
  if (!text) return 0;
  return text.split(/\r?\n/).length;
}

function isTrackedSourcePath(relPath) {
  const norm = relPath.replace(/\\/g, '/');
  if (!SOURCE_ROOTS.some(root => norm.startsWith(`${root}/`))) return false;
  if (norm.split('/').some(seg => IGNORE_DIRS.has(seg))) return false;
  return SOURCE_EXTS.has(path.extname(norm).toLowerCase());
}

function walkSources(dirRel, out = []) {
  const abs = path.join(repoRoot, dirRel);
  if (!fs.existsSync(abs)) return out;
  for (const entry of fs.readdirSync(abs, { withFileTypes: true })) {
    if (IGNORE_DIRS.has(entry.name)) continue;
    const childRel = `${dirRel}/${entry.name}`;
    if (entry.isDirectory()) {
      walkSources(childRel, out);
    } else if (entry.isFile() && SOURCE_EXTS.has(path.extname(entry.name).toLowerCase())) {
      const content = fs.readFileSync(path.join(repoRoot, childRel), 'utf8');
      out.push({ path: childRel, lines: countLines(content), content });
    }
  }
  return out;
}

function getBaseLineCount(relPath) {
  const text = runGit(['show', `${baseRef}:${relPath}`], { allowFailure: true });
  return text ? countLines(text) : null;
}

function main() {
  const allSources = SOURCE_ROOTS.flatMap(root => walkSources(root));
  const oversized = allSources
    .filter(f => f.lines > MAX_NEW_FILE_LINES)
    .sort((a, b) => b.lines - a.lines);

  const hardErrors = [];
  const ratchetWarnings = [];

  // 1. Security hygiene: staged sensitive files
  const staged = runGit(['diff', '--cached', '--name-only'], { allowFailure: true })
    .split(/\r?\n/)
    .map(s => s.trim())
    .filter(Boolean);
  for (const file of staged) {
    const base = path.basename(file);
    if (base === '.env' || base.startsWith('.env.') && base !== '.env.example' || file.startsWith('temp/')) {
      hardErrors.push(`Sensitive/temp file staged: ${file}`);
    }
  }

  // 2. Frontend XSS hygiene: forbid v-html and raw innerHTML assignment in frontend/src
  for (const f of allSources) {
    if (!f.path.startsWith('frontend/src/')) continue;
    if (/\bv-html\s*=/.test(f.content) || /\.innerHTML\s*=/.test(f.content)) {
      hardErrors.push(`Unsafe HTML sink (v-html/innerHTML) detected in ${f.path}`);
    }
  }

  // 3. Ratchet check on modified + untracked source files vs baseRef
  const changedSet = new Set();
  for (const cmd of [
    ['diff', '--name-only', baseRef],
    ['diff', '--cached', '--name-only'],
    ['ls-files', '--others', '--exclude-standard'],
  ]) {
    const out = runGit(cmd, { allowFailure: true });
    for (const line of out.split(/\r?\n/)) {
      const norm = line.trim().replace(/\\/g, '/');
      if (norm && isTrackedSourcePath(norm)) changedSet.add(norm);
    }
  }

  for (const relPath of [...changedSet].sort()) {
    const abs = path.join(repoRoot, relPath);
    if (!fs.existsSync(abs)) continue;
    const curLines = countLines(fs.readFileSync(abs, 'utf8'));
    const baseLines = getBaseLineCount(relPath);
    if (baseLines === null) {
      if (curLines > MAX_NEW_FILE_LINES) {
        ratchetWarnings.push(`NEW file exceeds ${MAX_NEW_FILE_LINES} lines: ${relPath} (${curLines} lines)`);
      }
    } else if (curLines > MAX_NEW_FILE_LINES && curLines > baseLines) {
      ratchetWarnings.push(
        `OVERSIZED file grew (+${curLines - baseLines}): ${relPath} (${baseLines} -> ${curLines} lines, limit ${MAX_NEW_FILE_LINES})`
      );
    }
  }

  // Report
  console.log(`Ordo v2 Architecture Check (base=${baseRef}, limit=${MAX_NEW_FILE_LINES} lines)`);
  console.log(`Scanned ${allSources.length} source files; ${oversized.length} currently > ${MAX_NEW_FILE_LINES} lines.`);

  if (oversized.length > 0) {
    console.log(`\nTop ${Math.min(topN, oversized.length)} oversized source files:`);
    for (const f of oversized.slice(0, topN)) {
      console.log(`  ${String(f.lines).padStart(5, ' ')} lines  ${f.path}`);
    }
  }

  if (ratchetWarnings.length > 0) {
    console.log(`\n[WARN] Ratchet violations (${ratchetWarnings.length}):`);
    for (const w of ratchetWarnings) console.log(`  - ${w}`);
  } else {
    console.log('\n[PASS] Ratchet check: no new >600-line files and no oversized-file growth.');
  }

  if (hardErrors.length > 0) {
    console.error(`\n[FAIL] Hard hygiene violations (${hardErrors.length}):`);
    for (const e of hardErrors) console.error(`  - ${e}`);
    process.exit(1);
  }

  if (strict && ratchetWarnings.length > 0) {
    console.error('\n[FAIL] --strict enabled and ratchet violations found.');
    process.exit(1);
  }
  console.log('[PASS] Security & XSS hygiene checks passed.');
}

main();

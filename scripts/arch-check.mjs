#!/usr/bin/env node
/**
 * Ordo v2 Architecture, Boundary & Anti-Patch Fitness Check (zero external dependencies).
 *
 * Usage:
 *   node scripts/arch-check.mjs [--base HEAD] [--strict] [--top 12]
 *
 * Checks:
 *   1. Security & secret hygiene: no .env/temp files staged; no high-confidence plaintext secrets in changed files.
 *   2. Cross-layer architecture boundaries (see docs/change-guardrails.md):
 *      - frontend/src: no v-html/innerHTML, no direct :8001/agent-python, no direct fetch/EventSource to http(s)://, no CDN in index.html.
 *      - backend-java: no Spring Data JPA; non-gateway business modules must not instantiate HTTP clients.
 *      - agent-python: llm/adapters must not import workflows/video; workflows/video must not write user_ai_credentials or PUBLISHED status.
 *      - render-worker-node: zero production npm dependencies; static imports limited to node:* and relative paths.
 *   3. Immutability & test integrity:
 *      - Existing Flyway V*.sql migrations must never be modified/deleted/renamed vs --base (append-only).
 *      - Changed/added tests must not introduce @Disabled / pytest.skip / test.skip / it.skip (unless tagged arch-allow-skip).
 *   4. Ratchet rule: new source files <= 600 lines; existing >600-line files must not grow vs --base.
 *   5. Blast-radius & required-test routing: prints affected stacks and matching local verification commands.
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
const NON_GATEWAY_JAVA_PREFIXES = [
  'backend-java/src/main/java/com/ordo/modules/workspace/',
  'backend-java/src/main/java/com/ordo/modules/item/',
  'backend-java/src/main/java/com/ordo/modules/importer/',
];
const SECRET_PATTERNS = [
  { name: 'OpenAI project API key', re: /\bsk-proj-[A-Za-z0-9_-]{20,}\b/ },
  { name: 'GitHub PAT', re: /\b(?:ghp|gho|ghu|ghs)_[A-Za-z0-9]{24,}\b/ },
  { name: 'Google API key', re: /\bAIza[0-9A-Za-z_-]{30,}\b/ },
  { name: 'AWS access key', re: /\bAKIA[0-9A-Z]{16}\b/ },
  { name: 'Private key block', re: /-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----/ },
];
const SKIP_TEST_PATTERNS = [
  /@Disabled\b/,
  /@pytest\.mark\.skip\b/,
  /\bpytest\.skip\s*\(/,
  /\b(?:test|it|describe)\.skip\s*\(/,
];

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
      maxBuffer: 16 * 1024 * 1024,
    }).trimEnd();
  } catch (err) {
    if (allowFailure) return '';
    throw err;
  }
}

function countLines(text) {
  if (!text) return 0;
  return text.replace(/\r?\n$/, '').split(/\r?\n/).length;
}

function normalizePath(p) {
  return String(p || '').trim().replace(/\\/g, '/');
}

function isTrackedSourcePath(relPath) {
  const norm = normalizePath(relPath);
  if (!SOURCE_ROOTS.some(root => norm.startsWith(`${root}/`))) return false;
  if (norm.startsWith('render-worker-node/tests/')) return false;
  if (norm.split('/').some(seg => IGNORE_DIRS.has(seg))) return false;
  return SOURCE_EXTS.has(path.extname(norm).toLowerCase());
}

function isTestFilePath(relPath) {
  const norm = normalizePath(relPath);
  if (norm.startsWith('backend-java/src/test/') && norm.endsWith('.java')) return true;
  if (norm.startsWith('agent-python/tests/') && norm.endsWith('.py')) return true;
  if (norm.startsWith('render-worker-node/tests/') && /\.(?:m?js|ts)$/.test(norm)) return true;
  return false;
}

function walkSources(dirRel, out = []) {
  const abs = path.join(repoRoot, dirRel);
  if (!fs.existsSync(abs)) return out;
  for (const entry of fs.readdirSync(abs, { withFileTypes: true })) {
    if (IGNORE_DIRS.has(entry.name)) continue;
    const childRel = `${dirRel}/${entry.name}`;
    if (childRel === 'render-worker-node/tests') continue;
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

function collectChangedFiles() {
  const trackedChanged = new Set();
  const untracked = new Set();
  for (const cmd of [
    ['diff', '--name-only', baseRef],
    ['diff', '--cached', '--name-only'],
  ]) {
    for (const line of runGit(cmd, { allowFailure: true }).split(/\r?\n/)) {
      const norm = normalizePath(line);
      if (norm && !norm.startsWith('temp/')) trackedChanged.add(norm);
    }
  }
  for (const line of runGit(['ls-files', '--others', '--exclude-standard'], { allowFailure: true }).split(/\r?\n/)) {
    const norm = normalizePath(line);
    if (norm && !norm.startsWith('temp/')) untracked.add(norm);
  }
  const allChanged = new Set([...trackedChanged, ...untracked]);
  return { trackedChanged, untracked, allChanged };
}

function checkStagedSensitiveFiles(hardErrors) {
  const staged = runGit(['diff', '--cached', '--name-only'], { allowFailure: true })
    .split(/\r?\n/)
    .map(normalizePath)
    .filter(Boolean);
  for (const file of staged) {
    const base = path.basename(file);
    if (base === '.env' || (base.startsWith('.env.') && base !== '.env.example') || file.startsWith('temp/')) {
      hardErrors.push(`Sensitive/temp file staged: ${file}`);
    }
  }
}

function checkCrossLayerBoundaries(allSources, hardErrors) {
  for (const f of allSources) {
    const p = f.path;
    const content = f.content;

    // 1. Frontend boundaries & XSS
    if (p.startsWith('frontend/src/')) {
      if (/\bv-html\s*=/.test(content) || /\.innerHTML\s*=/.test(content)) {
        hardErrors.push(`[XSS] Unsafe HTML sink (v-html/innerHTML) in ${p}`);
      }
      if (/(?:127\.0\.0\.1|localhost):8001\b|\bagent-python\b/.test(content)) {
        hardErrors.push(`[Boundary] Frontend must not address internal Python service directly: ${p}`);
      }
      if (/\b(?:fetch|EventSource)\s*\(\s*['"`]https?:\/\//.test(content)) {
        hardErrors.push(`[Boundary] Frontend must call relative /api/* via Java gateway, not direct external URL: ${p}`);
      }
    }

    // 2. Java boundaries
    if (p.startsWith('backend-java/src/main/')) {
      if (/import\s+org\.springframework\.data\.jpa\b/.test(content)) {
        hardErrors.push(`[Boundary] Spring Data JPA is forbidden (use MyBatis-Plus/JdbcTemplate): ${p}`);
      }
      if (NON_GATEWAY_JAVA_PREFIXES.some(prefix => p.startsWith(prefix))) {
        if (/import\s+(?:java\.net\.http\.HttpClient|org\.springframework\.web\.client\.(?:RestTemplate|RestClient)|org\.springframework\.web\.reactive\.function\.client\.WebClient)\b/.test(content)) {
          hardErrors.push(`[Boundary] Non-gateway business module must not create direct HTTP clients: ${p}`);
        }
      }
    }

    // 3. Python boundaries
    if (p.startsWith('agent-python/app/llm/adapters/')) {
      if (/^\s*(?:from|import)\s+app\.(?:workflows|video)\b/m.test(content)) {
        hardErrors.push(`[Boundary] LLM adapter layer must not import app.workflows/app.video: ${p}`);
      }
    }
    if (p.startsWith('agent-python/app/workflows/') || p.startsWith('agent-python/app/video/')) {
      if (/\b(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+user_ai_credentials\b/i.test(content)) {
        hardErrors.push(`[Boundary] Python workflows must not mutate user_ai_credentials: ${p}`);
      }
      if (/\bUPDATE\s+items\b[\s\S]{0,160}\bPUBLISHED\b/i.test(content)) {
        hardErrors.push(`[Boundary] Python workflows must not set items status to PUBLISHED: ${p}`);
      }
    }

    // 4. Render worker static import boundaries (exclude tests/)
    if (p.startsWith('render-worker-node/') && !p.startsWith('render-worker-node/tests/')) {
      const staticImportRe = /^\s*import\s+[^'"]*?from\s+['"]([^'"]+)['"]/gm;
      let m;
      while ((m = staticImportRe.exec(content)) !== null) {
        const spec = m[1];
        if (!spec.startsWith('node:') && !spec.startsWith('./') && !spec.startsWith('../')) {
          hardErrors.push(`[Boundary] render-worker-node must stay zero-prod-dep (illegal static import '${spec}'): ${p}`);
        }
      }
    }
  }

  // Frontend index.html CDN check
  const indexHtmlPath = path.join(repoRoot, 'frontend/index.html');
  if (fs.existsSync(indexHtmlPath)) {
    const html = fs.readFileSync(indexHtmlPath, 'utf8');
    if (/<(?:script|link)\b[^>]*(?:src|href)\s*=\s*['"]https?:\/\//i.test(html)) {
      hardErrors.push('[Boundary] External CDN <script>/<link> is forbidden in frontend/index.html');
    }
  }

  // Render worker package.json zero production dependencies check
  const workerPkgPath = path.join(repoRoot, 'render-worker-node/package.json');
  if (fs.existsSync(workerPkgPath)) {
    try {
      const pkg = JSON.parse(fs.readFileSync(workerPkgPath, 'utf8'));
      const prodDeps = pkg && pkg.dependencies && typeof pkg.dependencies === 'object' ? Object.keys(pkg.dependencies) : [];
      if (prodDeps.length > 0) {
        hardErrors.push(`[Boundary] render-worker-node/package.json must keep zero production dependencies (found: ${prodDeps.join(', ')})`);
      }
    } catch (err) {
      hardErrors.push(`[Boundary] Failed to parse render-worker-node/package.json: ${err.message}`);
    }
  }
}

function checkFlywayImmutability(hardErrors) {
  const migrationDir = 'backend-java/src/main/resources/db/migration';
  const nameStatus = runGit(['diff', '--name-status', baseRef, '--', migrationDir], { allowFailure: true });
  for (const line of nameStatus.split(/\r?\n/)) {
    if (!line.trim()) continue;
    const parts = line.split('\t');
    const status = parts[0].trim();
    const targetFile = normalizePath(parts[1] || '');
    if (!targetFile || !/\/V\d+__.*\.sql$/i.test(targetFile)) continue;
    if (!status.startsWith('A')) {
      hardErrors.push(`[Flyway] Existing migration must never be modified/deleted/renamed (${status}): ${targetFile}`);
    }
  }
}

function checkChangedSecretsAndSkippedTests(trackedChanged, untracked, hardErrors) {
  // Plaintext secret scan on changed non-test files
  for (const relPath of [...trackedChanged, ...untracked]) {
    if (isTestFilePath(relPath) || relPath.endsWith('.md') || relPath.startsWith('evaluation/')) continue;
    const abs = path.join(repoRoot, relPath);
    if (!fs.existsSync(abs) || fs.statSync(abs).isDirectory()) continue;
    const ext = path.extname(relPath).toLowerCase();
    if (!new Set(['.java', '.py', '.vue', '.js', '.mjs', '.ts', '.yml', '.yaml', '.json', '.properties', '.sql', '.sh']).has(ext)) {
      continue;
    }
    const content = fs.readFileSync(abs, 'utf8');
    for (const pat of SECRET_PATTERNS) {
      if (pat.re.test(content)) {
        hardErrors.push(`[Secret] Potential plaintext ${pat.name} detected in ${relPath}`);
      }
    }
  }

  // Test-skip anti-cheat check on newly added test lines
  for (const relPath of [...trackedChanged]) {
    if (!isTestFilePath(relPath)) continue;
    const diff = runGit(['diff', '-U0', baseRef, '--', relPath], { allowFailure: true });
    for (const line of diff.split(/\r?\n/)) {
      if (!line.startsWith('+') || line.startsWith('+++')) continue;
      const added = line.slice(1);
      if (added.includes('arch-allow-skip')) continue;
      if (SKIP_TEST_PATTERNS.some(re => re.test(added))) {
        hardErrors.push(`[TestIntegrity] Newly added test skip/disable detected in ${relPath}: ${added.trim().slice(0, 90)}`);
      }
    }
  }
  for (const relPath of [...untracked]) {
    if (!isTestFilePath(relPath)) continue;
    const abs = path.join(repoRoot, relPath);
    if (!fs.existsSync(abs)) continue;
    for (const line of fs.readFileSync(abs, 'utf8').split(/\r?\n/)) {
      if (line.includes('arch-allow-skip')) continue;
      if (SKIP_TEST_PATTERNS.some(re => re.test(line))) {
        hardErrors.push(`[TestIntegrity] New test file contains skip/disable in ${relPath}: ${line.trim().slice(0, 90)}`);
      }
    }
  }
}

function summarizeBlastRadius(allChanged) {
  const domains = {
    java: [],
    python: [],
    frontend: [],
    worker: [],
    migration: [],
    docs: [],
  };
  for (const p of allChanged) {
    if (p.startsWith('backend-java/src/main/resources/db/migration/')) domains.migration.push(p);
    if (p.startsWith('backend-java/')) domains.java.push(p);
    else if (p.startsWith('agent-python/')) domains.python.push(p);
    else if (p.startsWith('frontend/')) domains.frontend.push(p);
    else if (p.startsWith('render-worker-node/')) domains.worker.push(p);
    else if (p.startsWith('docs/') || p === 'AGENTS.md' || p === 'HANDOFF.md') domains.docs.push(p);
  }
  const activeCodeStacks = ['java', 'python', 'frontend', 'worker'].filter(k => domains[k].length > 0);
  const requiredChecks = [];
  if (domains.java.length > 0) requiredChecks.push('backend-java: cd backend-java && .\\mvnw.cmd test (JDK 17)');
  if (domains.python.length > 0) requiredChecks.push('agent-python: cd agent-python && uv run pytest -q');
  if (domains.worker.length > 0) requiredChecks.push('render-worker-node: npm --prefix render-worker-node test');
  if (domains.frontend.length > 0) {
    requiredChecks.push('frontend: npm --prefix frontend run build (+ node evaluation/ui-check.mjs if UI changed)');
  }
  return { domains, activeCodeStacks, requiredChecks };
}

function main() {
  const allSources = SOURCE_ROOTS.flatMap(root => walkSources(root));
  const oversized = allSources
    .filter(f => f.lines > MAX_NEW_FILE_LINES)
    .sort((a, b) => b.lines - a.lines);

  const hardErrors = [];
  const ratchetWarnings = [];
  const { trackedChanged, untracked, allChanged } = collectChangedFiles();

  // 1. Staged sensitive files
  checkStagedSensitiveFiles(hardErrors);

  // 2. Cross-layer boundaries & XSS hygiene
  checkCrossLayerBoundaries(allSources, hardErrors);

  // 3. Flyway immutability & secret/test-skip anti-cheat
  checkFlywayImmutability(hardErrors);
  checkChangedSecretsAndSkippedTests(trackedChanged, untracked, hardErrors);

  // 4. Ratchet check on modified + untracked source files vs baseRef
  const changedSources = [...allChanged].filter(isTrackedSourcePath).sort();
  for (const relPath of changedSources) {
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

  // 5. Blast-radius & required verification routing
  const { domains, activeCodeStacks, requiredChecks } = summarizeBlastRadius(allChanged);
  if (allChanged.size > 0) {
    const parts = Object.entries(domains)
      .filter(([, arr]) => arr.length > 0)
      .map(([k, arr]) => `${k}=${arr.length}`);
    console.log(`\nBlast radius (${allChanged.size} changed files): ${parts.join(', ') || 'other'}`);
    if (activeCodeStacks.length >= 3 && changedSources.length > 20) {
      console.log(`  [NOTE] Large cross-stack change (${activeCodeStacks.length} stacks, ${changedSources.length} source files) — verify each stack and consider logical commits.`);
    }
    if (requiredChecks.length > 0) {
      console.log('Required local verification commands for changed stacks:');
      for (const cmd of requiredChecks) console.log(`  - ${cmd}`);
    }
  }

  if (ratchetWarnings.length > 0) {
    console.log(`\n[WARN] Ratchet violations (${ratchetWarnings.length}):`);
    for (const w of ratchetWarnings) console.log(`  - ${w}`);
  } else {
    console.log('\n[PASS] Ratchet check: no new >600-line files and no oversized-file growth.');
  }

  if (hardErrors.length > 0) {
    console.error(`\n[FAIL] Hard boundary/hygiene violations (${hardErrors.length}):`);
    for (const e of hardErrors) console.error(`  - ${e}`);
    process.exit(1);
  }

  if (strict && ratchetWarnings.length > 0) {
    console.error('\n[FAIL] --strict enabled and ratchet violations found.');
    process.exit(1);
  }
  console.log('[PASS] Boundary, Flyway immutability, test integrity & security checks passed.');
}

main();

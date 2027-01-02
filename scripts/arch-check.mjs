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
 *      - agent-python: llm/adapters must not import workflows/video; workflows/video must not write user_providers or PUBLISHED status.
 *      - render-worker-node: zero production npm dependencies; static imports limited to node:* and relative paths.
 *   3. Immutability & test integrity:
 *      - Existing Flyway V*.sql migrations must never be modified/deleted/renamed vs --base (append-only).
 *      - Changed/added tests must not introduce @Disabled / pytest.skip / test.skip / it.skip (unless tagged arch-allow-skip).
 *   4. Ratchet rule: new source & CSS files <= 600 lines; existing >600-line files must not grow vs --base.
 *   5. Cross-stack catalog parity: BGM IDs, Voice IDs & legacy remaps, Subtitle styles, SQL-vs-Python builtin styles,
 *      and recommendedStyle references stay synchronized across Python, Java, Flyway SQL, and Frontend.
 *   6. Doc/Rule/Docker anti-drift: AGENTS.md byte/line budget, phantom symbol regression guard, dead doc/rule path scan,
 *      Docker Compose required env parity, and strict Flyway migration doc-sync gate.
 *   7. Blast-radius, [DOC-SYNC] reminders & required-test routing: prints affected stacks and matching verification commands.
 */

import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import {
  checkAgentsMdBudget,
  checkDocAndRulePaths,
  checkDockerComposeParity,
  checkPhantomSymbols,
  checkStrictMigrationDocSync,
  collectDocSyncReminders,
} from './arch-doc-checks.mjs';

const MAX_NEW_FILE_LINES = 600;
const SOURCE_ROOTS = [
  'backend-java/src/main',
  'agent-python/app',
  'frontend/src',
  'render-worker-node',
];
const SOURCE_EXTS = new Set(['.java', '.py', '.vue', '.js', '.mjs', '.ts', '.css']);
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
      if (/\b(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+(?:user_providers|user_ai_credentials)\b/i.test(content)) {
        hardErrors.push(`[Boundary] Python workflows must not mutate user_providers: ${p}`);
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

function extractMatches(text, re, groupIdx = 1) {
  const out = [];
  let m;
  while ((m = re.exec(text)) !== null) {
    out.push(m[groupIdx]);
  }
  return out;
}

function extractBlock(text, startRe, endRe) {
  const start = startRe.exec(text);
  if (!start) return '';
  const tail = text.slice(start.index + start[0].length);
  const end = endRe.exec(tail);
  return end ? tail.slice(0, end.index) : tail;
}

function compareSets(label, leftName, leftSet, rightName, rightSet, hardErrors) {
  const missingInRight = [...leftSet].filter(x => !rightSet.has(x)).sort();
  const extraInRight = [...rightSet].filter(x => !leftSet.has(x)).sort();
  if (missingInRight.length > 0 || extraInRight.length > 0) {
    const parts = [];
    if (missingInRight.length > 0) parts.push(`missing in ${rightName}: [${missingInRight.join(', ')}]`);
    if (extraInRight.length > 0) parts.push(`extra in ${rightName}: [${extraInRight.join(', ')}]`);
    hardErrors.push(`[CatalogParity] ${label} mismatch (${leftName} vs ${rightName}): ${parts.join('; ')}`);
  }
}

function compareMaps(label, leftName, leftMap, rightName, rightMap, hardErrors) {
  const keys = new Set([...leftMap.keys(), ...rightMap.keys()]);
  const diffs = [];
  for (const k of [...keys].sort()) {
    if (leftMap.get(k) !== rightMap.get(k)) {
      diffs.push(`${k}: ${leftName}=${leftMap.get(k) ?? '<missing>'} vs ${rightName}=${rightMap.get(k) ?? '<missing>'}`);
    }
  }
  if (diffs.length > 0) {
    hardErrors.push(`[CatalogParity] ${label} mismatch: ${diffs.join('; ')}`);
  }
}

function checkCrossStackCatalogParity(hardErrors) {
  const readText = rel => {
    const abs = path.join(repoRoot, rel);
    return fs.existsSync(abs) ? fs.readFileSync(abs, 'utf8').replace(/\r\n/g, '\n') : '';
  };

  // 1. Built-in BGM IDs: Python (authoritative) vs Java vs Frontend
  const pyBgmSrc = readText('agent-python/app/video/audio/bgm_catalog.py');
  const javaAssetSrc = readText('backend-java/src/main/java/com/ordo/modules/video/VideoAssetService.java');
  const fePreviewSrc = readText('frontend/src/composables/video/useVideoAudioPreview.js');
  const pyBgmBlock = extractBlock(pyBgmSrc, /BUILTIN_BGM_CATALOG[^=]*=\s*\(/, /\n\)/);
  const javaBgmBlock = extractBlock(javaAssetSrc, /FALLBACK_BUILTIN_BGMS\s*=\s*List\.of\(/, /\n\s*\);/);
  const feBgmBlock = extractBlock(fePreviewSrc, /FALLBACK_BUILTIN_BGMS\s*=\s*\[/, /\n\];/);

  const pyBgmIds = new Set(extractMatches(pyBgmBlock, /"id"\s*:\s*"([^"]+)"/g));
  const javaBgmIds = new Set(extractMatches(javaBgmBlock, /(?:offlineBgm\(\s*"|"id"\s*,\s*")([^"]+)"/g));
  const feBgmIds = new Set(extractMatches(feBgmBlock, /\bid\s*:\s*'([^']+)'/g));
  if (pyBgmIds.size === 0) hardErrors.push('[CatalogParity] Failed to parse Python BUILTIN_BGM_CATALOG');
  compareSets('Built-in BGM IDs', 'Python', pyBgmIds, 'Java', javaBgmIds, hardErrors);
  compareSets('Built-in BGM IDs', 'Python', pyBgmIds, 'Frontend', feBgmIds, hardErrors);

  // 2. Voice IDs & legacy remaps: Python (authoritative) vs Java vs Frontend
  const pyTtsSrc = readText('agent-python/app/tts/edge_tts_service.py');
  const javaOptSrc = readText('backend-java/src/main/java/com/ordo/modules/video/VideoCinemaOptions.java');
  const feConstSrc = readText('frontend/src/composables/video/videoStudioConstants.js');

  const pyVoiceBlock = extractBlock(pyTtsSrc, /VOICE_PRESETS[^=]*=\s*\(/, /\n\)/);
  const javaVoiceBlock = extractBlock(javaOptSrc, /VALID_VOICE_IDS\s*=\s*Set\.of\(/, /\n\s*\);/);
  const feVoiceBlock = extractBlock(feConstSrc, /voicePresetOptions\s*=\s*\[/, /\n\];/);

  const pyVoiceIds = new Set(extractMatches(pyVoiceBlock, /"id"\s*:\s*"([^"]+)"/g));
  const javaVoiceIds = new Set(extractMatches(javaVoiceBlock, /"([^"]+)"/g));
  const feVoiceIds = new Set(extractMatches(feVoiceBlock, /\bvalue\s*:\s*'([^']+)'/g));
  if (pyVoiceIds.size === 0) hardErrors.push('[CatalogParity] Failed to parse Python VOICE_PRESETS');
  compareSets('Voice preset IDs', 'Python', pyVoiceIds, 'Java', javaVoiceIds, hardErrors);
  compareSets('Voice preset IDs', 'Python', pyVoiceIds, 'Frontend', feVoiceIds, hardErrors);

  const parsePairMap = (block, re) => {
    const map = new Map();
    let m;
    while ((m = re.exec(block)) !== null) map.set(m[1], m[2]);
    return map;
  };
  const pyLegacyMap = parsePairMap(
    extractBlock(pyTtsSrc, /LEGACY_VOICE_REMAP[^=]*=\s*\{/, /\n\}/),
    /"([^"]+)"\s*:\s*"([^"]+)"/g
  );
  const javaLegacyMap = parsePairMap(
    extractBlock(javaOptSrc, /LEGACY_VOICE_REMAP\s*=\s*Map\.of\(/, /\n\s*\);/),
    /"([^"]+)"\s*,\s*"([^"]+)"/g
  );
  const feLegacyMap = parsePairMap(
    extractBlock(fePreviewSrc, /LEGACY_VOICE_REMAP\s*=\s*\{/, /\n\};/),
    /'([^']+)'\s*:\s*'([^']+)'/g
  );
  compareMaps('Legacy voice remap', 'Python', pyLegacyMap, 'Java', javaLegacyMap, hardErrors);
  compareMaps('Legacy voice remap', 'Python', pyLegacyMap, 'Frontend', feLegacyMap, hardErrors);

  // 3. Subtitle styles: Java vs Frontend
  const javaSubBlock = extractBlock(javaOptSrc, /VALID_SUBTITLE_STYLES\s*=\s*Set\.of\(/, /\n\s*\);/);
  const feSubBlock = extractBlock(feConstSrc, /subtitleStyleOptions\s*=\s*\[/, /\n\];/);
  const javaSubIds = new Set(extractMatches(javaSubBlock, /"([^"]+)"/g));
  const feSubIds = new Set(extractMatches(feSubBlock, /\bvalue\s*:\s*'([^']+)'/g));
  compareSets('Subtitle styles', 'Java', javaSubIds, 'Frontend', feSubIds, hardErrors);

  // 4. Built-in visual styles (Python builtins*.py vs Flyway SQL migrations) + recommendedStyle integrity
  const stylesDir = path.join(repoRoot, 'agent-python/app/video/styles');
  const pyStyleSlugs = new Set();
  if (fs.existsSync(stylesDir)) {
    for (const file of fs.readdirSync(stylesDir).filter(f => /^builtins.*\.py$/.test(f)).sort()) {
      const src = fs.readFileSync(path.join(stylesDir, file), 'utf8');
      for (const slug of extractMatches(src, /"slug"\s*:\s*"(ordo-[a-z0-9-]+)"/g)) {
        pyStyleSlugs.add(slug);
      }
    }
  }
  const migDir = path.join(repoRoot, 'backend-java/src/main/resources/db/migration');
  const sqlStyleSlugs = new Set();
  if (fs.existsSync(migDir)) {
    const migFiles = fs.readdirSync(migDir)
      .filter(f => /^V\d+__.*\.sql$/i.test(f))
      .sort((a, b) => Number(a.match(/^V(\d+)__/i)[1]) - Number(b.match(/^V(\d+)__/i)[1]));
    for (const file of migFiles) {
      const sql = fs.readFileSync(path.join(migDir, file), 'utf8');
      const delRe = /DELETE\s+FROM\s+video_styles[\s\S]*?slug\s+IN\s*\(([^)]+)\)/gi;
      let dm;
      while ((dm = delRe.exec(sql)) !== null) {
        for (const s of extractMatches(dm[1], /'(ordo-[a-z0-9-]+)'/g)) sqlStyleSlugs.delete(s);
      }
      for (const s of extractMatches(sql, /'style_builtin_[^']+'\s*,\s*NULL\s*,\s*'(ordo-[a-z0-9-]+)'/g)) {
        sqlStyleSlugs.add(s);
      }
    }
  }
  if (pyStyleSlugs.size === 0) hardErrors.push('[CatalogParity] Failed to parse Python builtin style slugs');
  compareSets('Built-in visual style slugs', 'Python', pyStyleSlugs, 'Flyway SQL', sqlStyleSlugs, hardErrors);

  // 5. Verify every BGM recommendedStyle points to an existing built-in style slug
  for (const recStyle of extractMatches(pyBgmBlock, /"recommendedStyle"\s*:\s*"([^"]+)"/g)) {
    if (!pyStyleSlugs.has(recStyle)) {
      hardErrors.push(`[CatalogParity] BGM recommendedStyle '${recStyle}' does not exist in built-in styles`);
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
    if (p.endsWith('.md')) {
      domains.docs.push(p);
      continue;
    }
    if (p.startsWith('backend-java/src/main/resources/db/migration/')) domains.migration.push(p);
    if (p.startsWith('backend-java/')) domains.java.push(p);
    else if (p.startsWith('agent-python/')) domains.python.push(p);
    else if (p.startsWith('frontend/')) domains.frontend.push(p);
    else if (p.startsWith('render-worker-node/')) domains.worker.push(p);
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

  // 3. Flyway immutability, secret/test-skip anti-cheat & cross-stack catalog parity
  checkFlywayImmutability(hardErrors);
  checkChangedSecretsAndSkippedTests(trackedChanged, untracked, hardErrors);
  checkCrossStackCatalogParity(hardErrors);

  // 3b. Doc/Rule/Docker anti-drift checks
  checkAgentsMdBudget(repoRoot, hardErrors);
  checkPhantomSymbols(repoRoot, hardErrors);
  checkDocAndRulePaths(repoRoot, hardErrors);
  checkDockerComposeParity(repoRoot, hardErrors);
  checkStrictMigrationDocSync(baseRef, allChanged, strict, hardErrors, runGit);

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
    const docSyncReminders = collectDocSyncReminders(allChanged, untracked, baseRef, runGit);
    if (docSyncReminders.length > 0) {
      console.log('Targeted [DOC-SYNC] checklist for this diff:');
      for (const r of docSyncReminders) console.log(`  [DOC-SYNC] ${r}`);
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
  console.log('[PASS] Boundary, catalog parity, doc/rule/Docker anti-drift, Flyway immutability, test integrity & security checks passed.');
}

main();

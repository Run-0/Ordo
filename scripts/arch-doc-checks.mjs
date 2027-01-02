/**
 * Zero-dependency documentation, rule-path, phantom-symbol & Docker parity checks
 * imported by scripts/arch-check.mjs.
 */

import fs from 'node:fs';
import path from 'node:path';

const MAX_AGENTS_BYTES = 4096;
const MAX_AGENTS_LINES = 100;

const PHANTOM_SYMBOLS = [
  { name: 'user_ai_credentials', re: /\buser_ai_credentials\b/, allowDualPattern: true },
  { name: 'BudgetGuardService', re: /\bBudgetGuardService\b/ },
  { name: 'video-studio.css', re: /(?<![A-Za-z0-9_-])video-studio\.css\b/ },
  { name: 'video-studio-v2.css', re: /(?<![A-Za-z0-9_-])video-studio-v2\.css\b/ },
  { name: 'SkiaRenderClient', re: /\bSkiaRenderClient\b/ },
  { name: 'VideoService.java', re: /(?<![A-Za-z0-9_])VideoService\.java\b/ },
];

const REPO_PATH_PREFIXES = [
  'backend-java/',
  'agent-python/',
  'frontend/',
  'render-worker-node/',
  'deploy/',
  'docs/',
  'evaluation/',
  'scripts/',
  '.veriloop/',
];
const EXACT_ROOT_DOCS = new Set(['AGENTS.md', 'HANDOFF.md', 'README.md']);
const IGNORED_EXAMPLE_PATHS = new Set([
  '.env',
  'deploy/.env',
  'temp/',
  'temp',
  '.local/',
  '.local',
]);

function countLines(text) {
  if (!text) return 0;
  return text.replace(/\r?\n$/, '').split(/\r?\n/).length;
}

function listFilesMatching(repoRoot, dirRel, extSet) {
  const abs = path.join(repoRoot, dirRel);
  if (!fs.existsSync(abs)) return [];
  const out = [];
  for (const entry of fs.readdirSync(abs, { withFileTypes: true })) {
    const rel = `${dirRel}/${entry.name}`;
    if (entry.isFile() && extSet.has(path.extname(entry.name).toLowerCase())) {
      out.push(rel);
    }
  }
  return out.sort();
}

function collectGovernedDocsAndRules(repoRoot) {
  const mdFiles = ['AGENTS.md'];
  for (const f of listFilesMatching(repoRoot, 'docs', new Set(['.md']))) {
    if (f === 'docs/remediation-plan.md') continue;
    mdFiles.push(f);
  }
  for (const dir of ['.veriloop/arch', '.veriloop/rules', '.veriloop/pitfalls', '.veriloop/adr']) {
    for (const f of listFilesMatching(repoRoot, dir, new Set(['.md']))) {
      mdFiles.push(f);
    }
  }
  const yamlFiles = [];
  if (fs.existsSync(path.join(repoRoot, '.veriloop/profile.yaml'))) {
    yamlFiles.push('.veriloop/profile.yaml');
  }
  for (const dir of ['.veriloop/arch', '.veriloop/rules', '.veriloop/patterns']) {
    for (const f of listFilesMatching(repoRoot, dir, new Set(['.yaml', '.yml']))) {
      yamlFiles.push(f);
    }
  }
  return { mdFiles, yamlFiles };
}

export function checkAgentsMdBudget(repoRoot, hardErrors) {
  const abs = path.join(repoRoot, 'AGENTS.md');
  if (!fs.existsSync(abs)) {
    hardErrors.push('[DocBudget] Root AGENTS.md is missing.');
    return;
  }
  const text = fs.readFileSync(abs, 'utf8');
  const bytes = Buffer.byteLength(text, 'utf8');
  const lines = countLines(text);
  if (bytes > MAX_AGENTS_BYTES) {
    hardErrors.push(`[DocBudget] AGENTS.md exceeds UTF-8 byte budget: ${bytes} B > ${MAX_AGENTS_BYTES} B.`);
  }
  if (lines > MAX_AGENTS_LINES) {
    hardErrors.push(`[DocBudget] AGENTS.md exceeds line budget: ${lines} lines > ${MAX_AGENTS_LINES} lines.`);
  }
}

export function checkPhantomSymbols(repoRoot, hardErrors) {
  const { mdFiles, yamlFiles } = collectGovernedDocsAndRules(repoRoot);
  for (const rel of [...mdFiles, ...yamlFiles]) {
    const abs = path.join(repoRoot, rel);
    if (!fs.existsSync(abs)) continue;
    const lines = fs.readFileSync(abs, 'utf8').split(/\r?\n/);
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      for (const sym of PHANTOM_SYMBOLS) {
        if (!sym.re.test(line)) continue;
        if (sym.allowDualPattern && rel.startsWith('.veriloop/patterns/') && line.includes('user_providers')) {
          continue;
        }
        hardErrors.push(`[PhantomSymbol] Retired/invalid symbol '${sym.name}' found in ${rel}:${i + 1}`);
      }
    }
  }
}

function stripFencedCodeBlocks(markdown) {
  const lines = markdown.split(/\r?\n/);
  const out = [];
  let inFence = false;
  for (const line of lines) {
    if (/^\s*```/.test(line)) {
      inFence = !inFence;
      out.push('');
      continue;
    }
    out.push(inFence ? '' : line);
  }
  return out.join('\n');
}

function isPlaceholderOrGlob(token) {
  return (
    /[\s*?{}<>|$'"]/.test(token) ||
    token.includes('...') ||
    token.includes('..') ||
    /xxx/i.test(token) ||
    /V20__/.test(token)
  );
}

function normalizeCandidateRepoPath(raw) {
  let clean = raw.trim().replace(/\\/g, '/');
  clean = clean.replace(/:(\d+(?:-\d+)?)$/, '');
  clean = clean.replace(/\/+$/, '');
  return clean;
}

function checkMarkdownPaths(repoRoot, fileRel, hardErrors) {
  const abs = path.join(repoRoot, fileRel);
  if (!fs.existsSync(abs)) return;
  const body = stripFencedCodeBlocks(fs.readFileSync(abs, 'utf8'));

  // 1. Relative markdown links: [label](target)
  const linkRe = /\[[^\]]+\]\(([^)\s]+)\)/g;
  let lm;
  while ((lm = linkRe.exec(body)) !== null) {
    const rawTarget = lm[1].trim();
    if (/^(?:https?:|mailto:|file:|#)/i.test(rawTarget)) continue;
    const cleanTarget = rawTarget.split('#')[0].split('?')[0];
    if (!cleanTarget || isPlaceholderOrGlob(cleanTarget)) continue;
    const resolved = path.resolve(repoRoot, path.dirname(fileRel), cleanTarget);
    if (!fs.existsSync(resolved)) {
      hardErrors.push(`[DocDeadPath] Broken Markdown link '${rawTarget}' in ${fileRel}`);
    }
  }

  // 2. Backticked repo-relative paths
  const tickRe = /`([^`\r\n]+)`/g;
  let tm;
  while ((tm = tickRe.exec(body)) !== null) {
    const raw = tm[1].trim();
    if (IGNORED_EXAMPLE_PATHS.has(raw)) continue;
    const isRootDoc = EXACT_ROOT_DOCS.has(raw);
    const hasRepoPrefix = REPO_PATH_PREFIXES.some(p => raw.startsWith(p));
    if (!isRootDoc && !hasRepoPrefix) continue;
    if (isPlaceholderOrGlob(raw)) continue;
    const candidate = normalizeCandidateRepoPath(raw);
    if (!candidate || IGNORED_EXAMPLE_PATHS.has(candidate)) continue;
    if (!fs.existsSync(path.join(repoRoot, candidate))) {
      hardErrors.push(`[DocDeadPath] Dead repo path '${candidate}' referenced in ${fileRel}`);
    }
  }
}

function checkYamlRulePaths(repoRoot, hardErrors) {
  // 1. .veriloop/profile.yaml codeowners_path
  const profileRel = '.veriloop/profile.yaml';
  const profileAbs = path.join(repoRoot, profileRel);
  if (fs.existsSync(profileAbs)) {
    const text = fs.readFileSync(profileAbs, 'utf8');
    const m = /^\s*codeowners_path:\s*(.+?)\s*$/m.exec(text);
    if (m) {
      const val = m[1].replace(/^['"]|['"]$/g, '').trim();
      if (val && val !== 'null' && val !== '~') {
        if (!fs.existsSync(path.join(repoRoot, val))) {
          hardErrors.push(`[RuleDeadPath] codeowners_path '${val}' does not exist (${profileRel})`);
        }
      }
    }
  }

  // 2. paths / watch_globs / rule_files in architecture.yaml and _index.yaml
  const targetYamls = ['.veriloop/arch/architecture.yaml', '.veriloop/rules/_index.yaml'];
  const watchedKeys = new Set(['paths', 'watch_globs', 'rule_files']);
  for (const rel of targetYamls) {
    const abs = path.join(repoRoot, rel);
    if (!fs.existsSync(abs)) continue;
    const lines = fs.readFileSync(abs, 'utf8').split(/\r?\n/);
    let activeKey = null;
    let activeIndent = -1;
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      if (!line.trim() || /^\s*#/.test(line)) continue;
      const indent = line.search(/\S/);
      const keyMatch = /^\s*([a-zA-Z0-9_]+)\s*:(.*)$/.exec(line);
      if (keyMatch) {
        const key = keyMatch[1];
        const rest = keyMatch[2].trim();
        if (watchedKeys.has(key)) {
          activeKey = key;
          activeIndent = indent;
          // Inline array: paths: ["a", "b"]
          if (rest.startsWith('[')) {
            const items = [...rest.matchAll(/["']([^"']+)["']/g)].map(x => x[1]);
            for (const item of items) verifyRulePathItem(repoRoot, rel, i + 1, item, hardErrors);
            activeKey = null;
          }
        } else if (indent <= activeIndent) {
          activeKey = null;
        }
        continue;
      }
      if (activeKey && indent > activeIndent) {
        const itemMatch = /^\s*-\s*["']?([^"'#\r\n]+?)["']?\s*(?:#.*)?$/.exec(line);
        if (itemMatch) {
          verifyRulePathItem(repoRoot, rel, i + 1, itemMatch[1].trim(), hardErrors);
        }
      } else if (indent <= activeIndent) {
        activeKey = null;
      }
    }
  }
}

function verifyRulePathItem(repoRoot, fileRel, lineNo, spec, hardErrors) {
  if (!spec || spec.startsWith('!')) return;
  if (!/[*?{}]/.test(spec)) {
    const clean = spec.replace(/\/+$/, '');
    if (!fs.existsSync(path.join(repoRoot, clean))) {
      hardErrors.push(`[RuleDeadPath] Concrete rule path '${spec}' does not exist (${fileRel}:${lineNo})`);
    }
    return;
  }
  const segs = spec.split('/');
  const staticPrefix = [];
  for (const seg of segs) {
    if (/[*?{}]/.test(seg)) break;
    staticPrefix.push(seg);
  }
  if (staticPrefix.length > 0) {
    const prefixPath = staticPrefix.join('/');
    if (!fs.existsSync(path.join(repoRoot, prefixPath))) {
      hardErrors.push(`[RuleDeadPath] Rule glob base '${prefixPath}' from '${spec}' does not exist (${fileRel}:${lineNo})`);
    }
  }
}

export function checkDocAndRulePaths(repoRoot, hardErrors) {
  const { mdFiles } = collectGovernedDocsAndRules(repoRoot);
  for (const rel of mdFiles) {
    checkMarkdownPaths(repoRoot, rel, hardErrors);
  }
  checkYamlRulePaths(repoRoot, hardErrors);
}

function extractComposeServiceBlock(yamlText, serviceName) {
  const lines = yamlText.split(/\r?\n/);
  let inServices = false;
  let inTarget = false;
  const block = [];
  for (const line of lines) {
    if (/^services:\s*$/.test(line)) {
      inServices = true;
      continue;
    }
    if (!inServices) continue;
    if (/^\S/.test(line) && !/^\s*#/.test(line)) {
      if (inTarget) break;
      inServices = false;
      continue;
    }
    const svcMatch = /^  ([a-zA-Z0-9_-]+):\s*$/.exec(line);
    if (svcMatch) {
      if (inTarget) break;
      if (svcMatch[1] === serviceName) inTarget = true;
      continue;
    }
    if (inTarget) block.push(line);
  }
  return block.join('\n');
}

export function checkDockerComposeParity(repoRoot, hardErrors) {
  const devRel = 'deploy/docker-compose.yml';
  const prodRel = 'deploy/docker-compose.prod.yml';
  const devAbs = path.join(repoRoot, devRel);
  const prodAbs = path.join(repoRoot, prodRel);

  if (fs.existsSync(devAbs)) {
    const devAgent = extractComposeServiceBlock(fs.readFileSync(devAbs, 'utf8'), 'agent-python');
    for (const envKey of ['BACKEND_BASE_URL', 'RENDER_WORKER_URL', 'INTERNAL_TOKEN', 'DATABASE_URL']) {
      if (!new RegExp(`^\\s+${envKey}:`, 'm').test(devAgent)) {
        hardErrors.push(`[DockerParity] ${devRel} agent-python is missing required env '${envKey}'`);
      }
    }
  }
  if (fs.existsSync(prodAbs)) {
    const prodAgent = extractComposeServiceBlock(fs.readFileSync(prodAbs, 'utf8'), 'agent-python');
    for (const envKey of ['BACKEND_BASE_URL', 'INTERNAL_TOKEN']) {
      if (!new RegExp(`^\\s+${envKey}:`, 'm').test(prodAgent)) {
        hardErrors.push(`[DockerParity] ${prodRel} agent-python is missing required env '${envKey}'`);
      }
    }
    if (/^\s+RENDER_WORKER_URL:\s*!reset\b/m.test(prodAgent)) {
      hardErrors.push(`[DockerParity] ${prodRel} agent-python must not reset RENDER_WORKER_URL`);
    }
  }
}

export function checkStrictMigrationDocSync(baseRef, allChanged, strict, hardErrors, runGit) {
  const migPrefix = 'backend-java/src/main/resources/db/migration/';
  const addedMigs = [];
  const nameStatus = runGit(['diff', '--name-status', baseRef, '--', migPrefix], { allowFailure: true });
  for (const line of nameStatus.split(/\r?\n/)) {
    const parts = line.split('\t');
    if (parts[0]?.trim().startsWith('A') && /\/V\d+__.*\.sql$/i.test(parts[1] || '')) {
      addedMigs.push(parts[1].trim().replace(/\\/g, '/'));
    }
  }
  for (const f of allChanged) {
    if (f.startsWith(migPrefix) && /\/V\d+__.*\.sql$/i.test(f) && !addedMigs.includes(f)) {
      const tracked = runGit(['ls-files', '--error-unmatch', f], { allowFailure: true });
      if (!tracked) addedMigs.push(f);
    }
  }
  if (addedMigs.length === 0) return;

  const syncedDocs = [
    'docs/dev-and-test.md',
    'docs/change-guardrails.md',
    '.veriloop/rules/cross-layer-contracts.md',
  ];
  if (!syncedDocs.some(d => allChanged.has(d))) {
    const msg = `[DocSync] New Flyway migration (${addedMigs.join(', ')}) requires syncing at least one of: ${syncedDocs.join(', ')}`;
    if (strict) hardErrors.push(msg);
    else console.log(`  [WARN] ${msg}`);
  }
}

export function collectDocSyncReminders(allChanged, untracked, baseRef, runGit) {
  const reminders = new Set();
  const changedArr = [...allChanged];
  if (changedArr.length === 0) return [];

  const hasMatch = re => changedArr.some(p => re.test(p));

  if (hasMatch(/^backend-java\/src\/main\/resources\/db\/migration\/V\d+__.*\.sql$/)) {
    reminders.add('Flyway migration changed -> review docs/dev-and-test.md & .veriloop/rules/cross-layer-contracts.md');
  }
  if (hasMatch(/controller\/.*\.java$/) || hasMatch(/^agent-python\/app\/.*router\.py$/)) {
    reminders.add('API route/controller changed -> review docs/dev-and-test.md & .veriloop/rules/cross-layer-contracts.md');
  }
  if (hasMatch(/^deploy\//) || hasMatch(/config\.py$/) || hasMatch(/application.*\.ya?ml$/)) {
    reminders.add('Deploy/env config changed -> review deploy/docker-compose*.yml, deploy/.env.example & docs/git-and-deps.md');
  }
  if (hasMatch(/(?:pom\.xml|pyproject\.toml|package\.json)$/)) {
    reminders.add('Dependency manifest changed -> review docs/git-and-deps.md, docs/roadmap.md & .veriloop/arch/overview.md');
  }
  if (hasMatch(/^backend-java\/src\/main\/java\/com\/ordo\/guard\//) || hasMatch(/^agent-python\/app\/llm\//)) {
    reminders.add('Guard/LLM security changed -> review AGENTS.md, docs/change-guardrails.md & .veriloop/patterns/*.yaml');
  }

  // Detect added/deleted/renamed files (tracked diff or newly added untracked source/config files)
  const nameStatus = runGit(['diff', '--name-status', baseRef], { allowFailure: true });
  const hasTrackedStructChange = nameStatus.split(/\r?\n/).some(line => /^[ADR]\d*\t/.test(line));
  const hasUntrackedCode = [...untracked].some(p => !p.endsWith('.md'));
  if (hasTrackedStructChange || hasUntrackedCode) {
    reminders.add('Files added/deleted/renamed -> review docs/dev-and-test.md, .veriloop/arch/architecture.yaml & .veriloop/rules/_index.yaml');
  }

  return [...reminders];
}

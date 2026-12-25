/**
 * Ordo V6 Headless Browser Render Sandbox Runner (sandbox_runner.mjs)
 *
 * Single-track HTML + CSS + SVG + Canvas browser rendering entrypoint with zero
 * third-party native Node dependencies. Runs inside a short-lived isolated child process.
 */

import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { annotateContactSheet, isHtmlSceneCode, runHtmlSceneJob } from './html_runner.mjs';

export async function runSandboxJob(job) {
  const mode = String(job?.mode || 'qc');
  if (mode === 'annotate_sheet') {
    return annotateContactSheet(job.inputPath, job.outputPath);
  }
  if (!isHtmlSceneCode(job?.code)) {
    throw new Error('该片段为早期旧版 Canvas 2D 格式，请点击「整段重新生成」升级为新版 16:9 引擎。');
  }
  return runHtmlSceneJob(job);
}

async function readStdin() {
  const chunks = [];
  for await (const chunk of process.stdin) {
    chunks.push(chunk);
  }
  return Buffer.concat(chunks).toString('utf8');
}

function writeAndExit(payload, code) {
  const serialized = JSON.stringify(payload);
  process.stdout.write(serialized, () => {
    process.exit(code);
  });
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url));
if (isMain) {
  (async () => {
    try {
      const raw = await readStdin();
      const job = JSON.parse(raw || '{}');
      const result = await runSandboxJob(job);
      writeAndExit(result, 0);
    } catch (err) {
      writeAndExit({ ok: false, error: err?.message || String(err) }, 1);
    }
  })();
}

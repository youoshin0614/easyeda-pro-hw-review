#!/usr/bin/env node
/**
 * JLCEDA Pro / EasyEDA Pro CLI wrapper for Windows PowerShell & AI Agents.
 *
 * Solves Windows PowerShell 5.1 stdout-capture loss, UTF-8 garbling, and argument
 * splitting when invoking `lceda-pro.exe` directly.
 *
 * Usage:
 *   node .agents/skills/easyeda-modular-design/scripts/lceda_cli.mjs doctor
 *   node .agents/skills/easyeda-modular-design/scripts/lceda_cli.mjs mode query
 *   node .agents/skills/easyeda-modular-design/scripts/lceda_cli.mjs session list
 *   node .agents/skills/easyeda-modular-design/scripts/lceda_cli.mjs doc api --class-name SCH_SourcePin
 *   node .agents/skills/easyeda-modular-design/scripts/lceda_cli.mjs invoke --session <SID> --code-file <script.js> [--args '<json>'] [--timeout 60000] [--save-evidence <out.json>]
 */

import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

function resolveExecutable() {
  const candidates = [
    process.env.LCEDA_PRO_BIN,
    'C:/Program Files/lceda-pro/lceda-pro.exe',
    'C:/Program Files/easyeda-pro/easyeda-pro.exe',
    'lceda-pro',
    'easyeda-pro',
  ].filter(Boolean);

  for (const cand of candidates) {
    if (cand.includes('/') || cand.includes('\\')) {
      if (fs.existsSync(cand)) return cand;
    } else {
      return cand;
    }
  }
  return 'lceda-pro';
}

function parseWrapperArgs(argv) {
  const forwardArgs = [];
  let evidencePath = null;

  for (let i = 0; i < argv.length; i += 1) {
    if (argv[i] === '--save-evidence') {
      if (i + 1 >= argv.length) {
        console.error('Error: --save-evidence requires a file path.');
        process.exit(2);
      }
      evidencePath = argv[i + 1];
      i += 1;
    } else {
      forwardArgs.push(argv[i]);
    }
  }

  return { forwardArgs, evidencePath };
}

function main() {
  const { forwardArgs, evidencePath } = parseWrapperArgs(process.argv.slice(2));
  if (forwardArgs.length === 0) {
    forwardArgs.push('--help');
  }

  const exe = resolveExecutable();
  const result = spawnSync(exe, forwardArgs, {
    encoding: 'utf8',
    windowsHide: true,
    maxBuffer: 50 * 1024 * 1024,
  });

  if (result.error) {
    console.error(
      JSON.stringify({
        ok: false,
        error: {
          code: 'SPAWN_ERROR',
          message: `Failed to spawn ${exe}: ${result.error.message}`,
        },
      }),
    );
    process.exit(1);
  }

  const stdout = (result.stdout || '').trim();
  const stderr = (result.stderr || '').trim();

  if (evidencePath && stdout) {
    fs.mkdirSync(path.dirname(path.resolve(evidencePath)), { recursive: true });
    fs.writeFileSync(evidencePath, stdout + '\n', 'utf8');
  }

  if (stdout) {
    process.stdout.write(stdout + '\n');
  }
  if (stderr) {
    process.stderr.write(stderr + '\n');
  }

  // If stdout is a JSON envelope with ok === false, propagate non-zero exit code.
  if (stdout.startsWith('{')) {
    try {
      const parsed = JSON.parse(stdout);
      if (parsed && parsed.ok === false) {
        process.exit(result.status && result.status !== 0 ? result.status : 1);
      }
    } catch {
      // Non-JSON output (e.g. --help); rely on process exit status.
    }
  }

  process.exit(result.status ?? 0);
}

main();

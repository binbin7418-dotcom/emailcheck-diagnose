#!/usr/bin/env node
'use strict';

const fs = require('fs');
const os = require('os');
const path = require('path');

function expandHome(p) {
  if (p === '~') return os.homedir();
  if (p.startsWith('~/') || p.startsWith('~\\')) {
    return path.join(os.homedir(), p.slice(2));
  }
  return p;
}

function printHelp() {
  console.log([
    'Install the emailcheck-diagnose skill.',
    '',
    'Usage:',
    '  npx github:binbin7418-dotcom/emailcheck-diagnose [--target <skills-dir>]',
    '  node scripts/install.js [--target <skills-dir>]',
    '',
    'Options:',
    '  --target <dir>  Skills directory to install into',
    '                  (default: $CLAUDE_SKILLS_DIR or ~/.claude/skills)',
    '  -h, --help      Show this help',
    '',
    'The skill is installed as <skills-dir>/emailcheck-diagnose/.',
  ].join('\n'));
}

let skillsDir = process.env.CLAUDE_SKILLS_DIR ||
  path.join(os.homedir(), '.claude', 'skills');

const args = process.argv.slice(2);
for (let i = 0; i < args.length; i++) {
  const arg = args[i];
  if (arg === '-h' || arg === '--help') {
    printHelp();
    process.exit(0);
  } else if (arg === '--target') {
    if (!args[i + 1]) {
      console.error('Missing value for --target');
      process.exit(1);
    }
    skillsDir = args[++i];
  } else if (arg.startsWith('--target=')) {
    skillsDir = arg.slice('--target='.length);
  } else if (!arg.startsWith('-')) {
    skillsDir = arg;
  } else {
    console.error('Unknown option: ' + arg);
    printHelp();
    process.exit(1);
  }
}

const root = path.resolve(__dirname, '..');
const dest = path.join(path.resolve(expandHome(skillsDir)), 'emailcheck-diagnose');
const files = [
  'SKILL.md',
  'README.md',
  'LICENSE',
  path.join('scripts', 'check.py'),
  path.join('scripts', 'install.js'),
];

for (const rel of ['SKILL.md', path.join('scripts', 'check.py')]) {
  if (!fs.existsSync(path.join(root, rel))) {
    console.error('Missing required file: ' + rel);
    process.exit(1);
  }
}

fs.mkdirSync(path.join(dest, 'scripts'), { recursive: true });

for (const rel of files) {
  const src = path.join(root, rel);
  const dst = path.join(dest, rel);
  if (!fs.existsSync(src)) continue;
  if (path.resolve(src) === path.resolve(dst)) continue;
  fs.mkdirSync(path.dirname(dst), { recursive: true });
  fs.copyFileSync(src, dst);
}

for (const rel of [path.join('scripts', 'check.py'), path.join('scripts', 'install.js')]) {
  try {
    fs.chmodSync(path.join(dest, rel), 0o755);
  } catch (_) {
    // Executable bit is not available on every platform; ignore.
  }
}

console.log('Installed emailcheck-diagnose to ' + dest);
console.log('Try it (free layer, no API key):');
console.log('  python3 ' + path.join(dest, 'scripts', 'check.py') +
  ' alice@example.com user@gmial.com');

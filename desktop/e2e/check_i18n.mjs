// Static missing-translation check for Dukaan Sarthi's 3-language UI (hinglish, hi, en).
// Run: node desktop/e2e/check_i18n.mjs
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', 'src');

function walk(dir) {
  const out = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...walk(full));
    else if (/\.(ts|tsx)$/.test(entry.name)) out.push(full);
  }
  return out;
}

const files = walk(root);
const issues = [];
let pickCount = 0;
let tAliasCount = 0;

for (const file of files) {
  const rel = path.relative(root, file).replace(/\\/g, '/');
  const src = fs.readFileSync(file, 'utf8');

  // Ensure pick(lang, a, b, c) is strictly 4-arg in strings.ts
  if (rel === 'i18n/strings.ts') {
    if (!/export const pick = \(lang: UILanguage, hinglish: string, hi: string, en: string\): string/.test(src)) {
      issues.push('i18n/strings.ts: pick() signature must require hinglish, hi, and en strings');
    }
    if (!/\ben:\s*\{/.test(src)) {
      issues.push('i18n/strings.ts: UI_STRINGS missing en entry');
    }
  }

  // Flag any legacy 2-arg t=(a,b)=>pick(uiLang,a,b) alias
  const badAlias = src.match(/const\s+t\s*=\s*\([^,)]+,[^,)]+\)\s*=>\s*pick\(/g);
  if (badAlias) {
    issues.push(`${rel}: found legacy 2-arg t() alias`);
  }

  // Flag any pick(...) call where the 4th literal string is empty ''
  const emptyEn = src.match(/\bpick\([^)]*,\s*(['"`])\1\s*\)/g);
  if (emptyEn) {
    issues.push(`${rel}: found empty English translation literal: ${emptyEn[0]}`);
  }

  // Count pick() and t() usages
  pickCount += (src.match(/\bpick\(/g) || []).length;
  if (/const\s+t\s*=\s*\([^,)]+,[^,)]+,[^,)]+\)\s*=>\s*pick\(/.test(src)) {
    tAliasCount += 1;
  }

  // Flag hardcoded 'english' legacy checks
  if (/'english'/.test(src) && rel !== 'i18n/strings.ts') {
    issues.push(`${rel}: found hardcoded legacy 'english' identifier`);
  }
}

console.log(`Scanned ${files.length} source files: ${pickCount} pick() occurrences, ${tAliasCount} 3-arg t() aliases.`);
if (issues.length > 0) {
  for (const issue of issues) console.error(`FAIL  ${issue}`);
  process.exit(1);
}
console.log('PASS  zero missing or legacy translation issues detected');

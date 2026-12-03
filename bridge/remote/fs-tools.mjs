// File I/O tools for the remote gateway, jailed to one project root (e.g. ~/Films/MyFilm).
// Read: any file under root (text, line window). Write: text files only (.md .lua .txt .json .csv),
// never .RPP or media; every overwrite/edit backs up the old file to <root>/_assistant/remote-backup/.
// Optional <root>/.gateway-rules.json (read at start) narrows writes per project:
//   { "readonly": ["STATE.md", "_assistant/revisi/"], "append_only": { "_assistant/changelog.md": "<line regex>" } }
// readonly: no edit/write/append (a trailing "/" covers the folder). append_only: append only, each line must match.
import fs from 'node:fs';
import path from 'node:path';

const WRITE_EXT = new Set(['.md', '.lua', '.txt', '.json', '.csv']);
const MAX_READ_LINES = 2000;
const MAX_WRITE_BYTES = 2_000_000;
const MAX_LIST = 500;
const BACKUP_DIR = path.join('_assistant', 'remote-backup');
const RULES_FILE = '.gateway-rules.json';
const RO = { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false };
const WR = { readOnlyHint: false, destructiveHint: true, idempotentHint: false, openWorldHint: false };
const ADD = { readOnlyHint: false, destructiveHint: false, idempotentHint: false, openWorldHint: false };

const relPath = { type: 'string', description: 'Path relative to the project root, e.g. "STATE.md" or "_assistant/changelog.md".' };

export const FS_TOOLS = [
  { name: 'fs_list', description: 'List files and folders in a project folder (non-recursive).', annotations: RO,
    inputSchema: { type: 'object', properties: { path: { ...relPath, description: 'Folder relative to project root ("" = root).' } } } },
  { name: 'fs_read', description: 'Read a text file from the project. Returns numbered lines; use offset/limit (max 2000 lines) for large files such as .RPP.', annotations: RO,
    inputSchema: { type: 'object', required: ['path'], properties: { path: relPath, offset: { type: 'number', description: '1-based first line' }, limit: { type: 'number' } } } },
  { name: 'fs_edit', description: 'Replace one exact occurrence of old_text with new_text in a text file (.md .lua .txt .json .csv). Fails if old_text is missing or not unique. Backs up the file first.', annotations: WR,
    inputSchema: { type: 'object', required: ['path', 'old_text', 'new_text'], properties: { path: relPath, old_text: { type: 'string' }, new_text: { type: 'string' } } } },
  { name: 'fs_append', description: 'Append text to the end of a text file (e.g. one line to _assistant/changelog.md). Adds a newline if missing.', annotations: ADD,
    inputSchema: { type: 'object', required: ['path', 'text'], properties: { path: relPath, text: { type: 'string' } } } },
  { name: 'fs_write', description: 'Create or overwrite a whole text file (.md .lua .txt .json .csv), e.g. a new ReaScript. Existing files are backed up first.', annotations: WR,
    inputSchema: { type: 'object', required: ['path', 'content'], properties: { path: relPath, content: { type: 'string' } } } }
];

const text = (t, isError = false) => ({ content: [{ type: 'text', text: t }], isError });

export class FsTools {
  constructor(root) {
    this.root = fs.realpathSync(root);
    const rulesPath = path.join(this.root, RULES_FILE);
    const rules = fs.existsSync(rulesPath) ? JSON.parse(fs.readFileSync(rulesPath, 'utf8')) : {};
    this.readonly = (rules.readonly || []).map((p) => String(p).toLowerCase());
    this.appendOnly = new Map(Object.entries(rules.append_only || {}).map(([k, v]) => [k.toLowerCase(), new RegExp(String(v))]));
  }

  rel(abs) {
    return path.relative(this.root, abs).split(path.sep).join('/');
  }

  guard(abs, op) {
    const rel = this.rel(abs).toLowerCase(); // macOS volumes are usually case-insensitive: STATE.md == state.md
    const ro = rel === RULES_FILE || this.readonly.some((p) => (p.endsWith('/') ? rel.startsWith(p) : rel === p));
    if (ro) {
      throw new Error(`${rel} is read-only from remote (${RULES_FILE}). Log the change as one fs_append line to the changelog instead; the local agent applies it.`);
    }
    if (this.appendOnly.has(rel) && op !== 'fs_append') {
      throw new Error(`${rel} is append-only from remote (${RULES_FILE}): use fs_append, never edit or overwrite.`);
    }
    return abs;
  }

  checkAppend(abs, t) {
    const re = this.appendOnly.get(this.rel(abs).toLowerCase());
    const bad = re ? t.replace(/\n$/, '').split('\n').filter((l) => !re.test(l)) : [];
    if (bad.length) {
      throw new Error(`line format rejected for ${this.rel(abs)} (must match ${re.source}): ${bad[0].slice(0, 120)}`);
    }
    return t;
  }

  resolve(rel = '') {
    const abs = path.resolve(this.root, String(rel));
    const real = fs.existsSync(abs) ? fs.realpathSync(abs) : path.join(fs.realpathSync(path.dirname(abs)), path.basename(abs));
    if (real !== this.root && !real.startsWith(this.root + path.sep)) {
      throw new Error(`path outside project root: ${rel}`);
    }
    return real;
  }

  writable(abs, op) {
    this.guard(abs, op);
    const ext = path.extname(abs).toLowerCase();
    if (!WRITE_EXT.has(ext)) {
      throw new Error(`write not allowed for ${ext || 'no extension'} (allowed: ${[...WRITE_EXT].join(' ')}). .RPP: use a ReaScript.`);
    }
    return abs;
  }

  backup(abs) {
    if (!fs.existsSync(abs)) return '';
    const stamp = new Date().toISOString().replace(/[:.]/g, '-');
    const dir = path.join(this.root, BACKUP_DIR);
    fs.mkdirSync(dir, { recursive: true });
    const dest = path.join(dir, `${path.relative(this.root, abs).replaceAll(path.sep, '__')}.${stamp}`);
    fs.copyFileSync(abs, dest);
    return path.relative(this.root, dest);
  }

  call(name, a = {}) {
    if (name === 'fs_list') {
      const dir = this.resolve(a.path || '');
      const rows = fs.readdirSync(dir, { withFileTypes: true }).slice(0, MAX_LIST)
        .map((e) => (e.isDirectory() ? `${e.name}/` : `${e.name}  (${fs.statSync(path.join(dir, e.name)).size} B)`));
      return text(rows.join('\n'));
    }
    if (name === 'fs_read') {
      const lines = fs.readFileSync(this.resolve(a.path), 'utf8').split('\n');
      const start = Math.max(1, Number(a.offset) || 1);
      const count = Math.min(MAX_READ_LINES, Number(a.limit) || MAX_READ_LINES);
      const out = lines.slice(start - 1, start - 1 + count).map((l, i) => `${start + i}\t${l}`);
      return text(`${out.join('\n')}\n[lines ${start}-${start + out.length - 1} of ${lines.length}]`);
    }
    if (name === 'fs_edit') {
      const abs = this.writable(this.resolve(a.path), name);
      const src = fs.readFileSync(abs, 'utf8');
      const n = src.split(String(a.old_text)).length - 1;
      if (n !== 1) return text(`old_text found ${n} times; must be exactly 1. No change.`, true);
      const bak = this.backup(abs);
      fs.writeFileSync(abs, src.replace(String(a.old_text), () => String(a.new_text)));
      return text(`edited ${a.path} (backup ${bak})`);
    }
    if (name === 'fs_append') {
      const abs = this.writable(this.resolve(a.path), name);
      const t = this.checkAppend(abs, String(a.text));
      fs.appendFileSync(abs, t.endsWith('\n') ? t : `${t}\n`);
      return text(`appended ${Buffer.byteLength(t)} B to ${a.path}`);
    }
    if (name === 'fs_write') {
      const abs = this.writable(this.resolve(a.path), name);
      const c = String(a.content);
      if (Buffer.byteLength(c) > MAX_WRITE_BYTES) return text('content too large', true);
      const bak = this.backup(abs);
      fs.writeFileSync(abs, c);
      return text(`wrote ${a.path} (${Buffer.byteLength(c)} B)${bak ? `, backup ${bak}` : ', new file'}`);
    }
    return text(`unknown fs tool ${name}`, true);
  }
}

// Remote MCP gateway for iqala-reaper-bridge, for Gemini Web "+ Custom" connector.
// Usage: node gateway.mjs [--root <project dir>] [--local] [--port N] [--rotate-token]
//   --root          enable fs_* tools jailed to this folder (e.g. ~/Films/MyFilm)
//   --local         loopback only (no Tailscale Funnel), for testing
//   --rotate-token  issue a new token (old URL stops working)
// Token: ~/.iqala-reaper-remote/token (0600). Ctrl+C stops the gateway and the Funnel.
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { ReaperRegistry } from './reaper-registry.mjs';
import { loadOrCreateToken, startFunnel, stopFunnel } from './vendor/tunnel.mjs';
import { createAmplifierServer, findFreePort } from './vendor/server.mjs';

const DEFAULT_PORT = 9595;
const STATE_DIR = path.join(os.homedir(), '.iqala-reaper-remote');
const FORCE_EXIT_MS = 1500;

const argv = process.argv.slice(2);
const local = argv.includes('--local');
const rotate = argv.includes('--rotate-token');
const portIdx = argv.indexOf('--port');
const rootIdx = argv.indexOf('--root');
const root = rootIdx >= 0 ? argv[rootIdx + 1].replace(/^~(?=\/|$)/, os.homedir()) : '';
const startPort = portIdx >= 0 ? Number(argv[portIdx + 1]) || DEFAULT_PORT : DEFAULT_PORT;

const token = loadOrCreateToken(STATE_DIR, rotate);
const port = await findFreePort(startPort);
const registry = new ReaperRegistry(root);
await registry.start();
const http = createAmplifierServer({ registry, token, port, publicUrl: '', stateDir: STATE_DIR });
await http.listen();

let mcpUrl = `http://127.0.0.1:${port}/mcp/${token}`;
let funnelStarted = false;
if (!local) {
  const funnel = startFunnel(port);
  if (!funnel.ok) {
    console.error(`Tailscale Funnel gagal: ${funnel.reason}`);
    for (const step of funnel.steps || []) console.error(`  ${step}`);
    registry.closeAll();
    await http.close();
    process.exit(1);
  }
  funnelStarted = true;
  http.setPublicUrl(funnel.publicUrl);
  mcpUrl = `${funnel.publicUrl}/mcp/${token}`;
}

const copied = spawnSync('pbcopy', { input: mcpUrl }).status === 0;
console.log('REAPER remote MCP online');
console.log(`  root  : ${registry.fs ? registry.fs.root : '(fs_* off, pakai --root)'}`);
console.log(`  tools : ${registry.listTools().map((t) => t.name).join(', ')}`);
console.log(`  health: http://127.0.0.1:${port}/health`);
console.log(`  URL   : ${mcpUrl}${copied ? '  (disalin ke clipboard)' : ''}`);
console.log('  Gemini: gemini.google.com > Connectors > + Custom > tempel URL. Ctrl+C untuk stop.');

let stopping = false;
const shutdown = async () => {
  if (stopping) process.exit(130);
  stopping = true;
  const force = setTimeout(() => process.exit(0), FORCE_EXIT_MS);
  registry.closeAll();
  await http.close();
  if (funnelStarted) stopFunnel();
  clearTimeout(force);
  process.exit(0);
};
process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);

// Registry for the remote gateway: iqala-reaper-bridge (server.py) + optional file I/O jailed to a project root.
// Shape matches vendor/server.mjs: listTools(), callTool(), projectDir, status, closeAll().
// projectDir and status are served by the public, tokenless /health route, so they stay empty:
// no local paths or upstream details leak through the Funnel.
// Annotations tell the web client which tools only read (auto) and which change things (ask first).
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { StdioMcpClient } from './vendor/stdio-client.mjs';
import { FS_TOOLS, FsTools } from './fs-tools.mjs';

const BRIDGE_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const PYTHON = '/usr/bin/python3';
const LEGACY_PROTOCOL = '2025-03-26';
const RO = { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false };
const CONTROL = { readOnlyHint: false, destructiveHint: false, idempotentHint: true, openWorldHint: false };
const ADDS = { readOnlyHint: false, destructiveHint: false, idempotentHint: false, openWorldHint: false };
const WRITES = { readOnlyHint: false, destructiveHint: true, idempotentHint: true, openWorldHint: false };
const BRIDGE_ANNOTATIONS = {
  reaper_status: RO,
  reaper_list_tracks: RO,
  reaper_list_items: RO,
  reaper_list_markers: RO,
  reaper_get_selection: RO,
  reaper_get_item_props: RO,
  reaper_list_fx: RO,
  reaper_transport: CONTROL,
  reaper_seek: CONTROL,
  reaper_play_range: CONTROL,
  reaper_reload_bridge: CONTROL,
  reaper_add_marker: ADDS,
  reaper_add_region: ADDS,
  reaper_render_range_to_wav: ADDS,
  reaper_save: WRITES,
  reaper_move_items: WRITES,
  reaper_rename_track: WRITES,
  reaper_rename_region: WRITES,
  reaper_delete_track: WRITES,
  reaper_delete_items: WRITES,
  reaper_add_track_with_item: ADDS,
  reaper_copy_items: ADDS
};

// server.py speaks the classic handshake (initialize), not 'server/discover'.
class BridgeClient extends StdioMcpClient {
  request(method, params, timeoutMs) {
    if (method === 'server/discover') {
      return super.request('initialize', {
        protocolVersion: LEGACY_PROTOCOL,
        capabilities: {},
        clientInfo: { name: 'reaper-remote', version: '0.2.0' }
      }, timeoutMs).then((result) => {
        this.notify('notifications/initialized', {});
        return result;
      });
    }
    return super.request(method, params, timeoutMs);
  }
}

export class ReaperRegistry {
  constructor(projectRoot = '') {
    this.client = new BridgeClient('reaper', PYTHON, ['-I', path.join(BRIDGE_DIR, 'server.py')], BRIDGE_DIR);
    this.fs = projectRoot ? new FsTools(projectRoot) : null;
    this.projectDir = '';
    this.tools = [];
    this.status = {};
  }

  async start() {
    await this.client.start();
    const upstream = await this.client.listTools();
    const bridge = upstream
      .filter((tool) => tool.name in BRIDGE_ANNOTATIONS)
      .map((tool) => ({ ...tool, annotations: BRIDGE_ANNOTATIONS[tool.name] }));
    this.tools = this.fs ? [...bridge, ...FS_TOOLS] : bridge;
  }

  listTools() {
    return this.tools;
  }

  async callTool(name, args = {}) {
    if (name.startsWith('fs_') && this.fs) {
      try {
        return this.fs.call(name, args);
      } catch (err) {
        return { content: [{ type: 'text', text: `Error: ${err.message}` }], isError: true };
      }
    }
    if (!(name in BRIDGE_ANNOTATIONS)) {
      throw new Error(`Tool not available remotely: ${name}`);
    }
    return this.client.callTool(name, args);
  }

  closeAll() {
    this.client.close();
  }
}

import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { chmod, mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const launch = fileURLToPath(new URL('./launch.mjs', import.meta.url));

test('no-MCP startup does not hydrate Muninn credentials; ordinary startup still checks them', async () => {
  const home = await mkdtemp(path.join(os.tmpdir(), 'pi-bootstrap-'));
  try {
    await mkdir(path.join(home, 'config'));
    const fixture = path.join(home, 'config/nix_secrets');
    await writeFile(fixture, 'MUNINN_MCP_TOKEN=synthetic\n');
    await chmod(fixture, 0o622);
    const run = (...args) => spawnSync(process.execPath, [launch, ...args], {
      cwd: home,
      env: { HOME: home, PATH: process.env.PATH, NEO_PROXY_URL: 'http://127.0.0.1:9/v1',
        PI_CODING_AGENT_DIR: path.join(home, 'agent') },
      encoding: 'utf8', timeout: 15000,
    });
    for (const args of [[], ['--no-mcp'], ['--no-extensions', '--', '--no-mcp'],
      ['--no-extensions', '--name', '--no-mcp'], ['--no-mcp', '--no-extensions', '-e', 'fixture.ts']]) {
      const denied = run('--offline', '--version', ...args);
      assert.ifError(denied.error);
      assert.equal(denied.status, 1);
      assert.match(denied.stderr, /Unsafe credential file permissions/);
    }
    const admitted = run('--offline', '--no-mcp', '--no-extensions', '--version');
    assert.ifError(admitted.error);
    assert.equal(admitted.status, 0, admitted.stderr);
    assert.match(admitted.stdout, /\d+\.\d+\.\d+/);
  } finally {
    await rm(home, { recursive: true, force: true });
  }
});

test('isolated Pi reaches RPC initialization without MCP, Muninn or the inherited token', async () => {
  const home = await mkdtemp(path.join(os.tmpdir(), 'pi-bootstrap-rpc-'));
  try {
    const guard = path.join(home, 'guard.cjs');
    await writeFile(guard, `
      if (require('node:path').basename(process.argv[1] || '') === 'host-entry.mjs') {
        require('node:assert/strict').equal(Object.hasOwn(process.env, 'MUNINN_MCP_TOKEN'), false);
        const fs = require('node:fs/promises');
        const open = fs.open;
        fs.open = (file, ...args) => {
          if (String(file) === ${JSON.stringify(path.join(home, 'config/nix_secrets'))}) {
            process.stderr.write('Unexpected Muninn credential hydration\\n');
            process.exit(93);
          }
          return open(file, ...args);
        };
        process.stderr.write('Credential guard active in Pi child\\n');
      }
    `);
    const result = spawnSync(process.execPath, [launch, '--offline', '--no-mcp', '--no-extensions',
      '--no-context-files', '--no-skills', '--no-session', '--mode', 'rpc'], {
      cwd: home,
      env: { HOME: home, PATH: process.env.PATH, NEO_PROXY_URL: 'http://127.0.0.1:9/v1',
        PI_CODING_AGENT_DIR: path.join(home, 'agent'), MUNINN_MCP_TOKEN: 'synthetic-inherited',
        NODE_OPTIONS: `--require ${JSON.stringify(guard)}` },
      input: '{"id":"probe","type":"get_commands"}\n', encoding: 'utf8', timeout: 15000,
    });
    assert.ifError(result.error);
    assert.equal(result.status, 0, result.stderr);
    assert.match(result.stderr, /Credential guard active in Pi child/);
    assert.doesNotMatch(result.stderr, /Unexpected Muninn credential hydration/);
    const events = result.stdout.trim().split('\n').map(line => JSON.parse(line));
    assert.ok(!events.some(event => event.type === 'extension_error'));
    const response = events.find(event => event.id === 'probe');
    assert.equal(response?.success, true, result.stdout);
    assert.ok(!response.data.commands.some(command => ['mcp', 'memory'].includes(command.name)));
  } finally {
    await rm(home, { recursive: true, force: true });
  }
});

import { execFileSync, spawn } from 'node:child_process';
import { accessSync, constants } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { sourceDir, prepareRuntime } from './runtime.mjs';
import { updateProfile } from './update.mjs';
import { loadMuninnCredential } from './credentials.mjs';

function bytecodeCli(env) {
  if (env.HUGINN_PI_ENGINE === 'node') return undefined;
  // Resolve the gitlink, not the submodule's working HEAD, so an old or
  // experimental binary can't shadow the engine pinned by this Config checkout.
  try {
    const pin = execFileSync('git', ['rev-parse', 'HEAD:huginn'], { cwd: sourceDir, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim();
    const cli = path.join(os.homedir(), '.cache/huginn-pi/bytecode', pin, `pi-${process.platform}-${process.arch}`, 'pi');
    accessSync(cli, constants.X_OK);
    return cli;
  } catch {
    return undefined;
  }
}

const agentDir = process.env.PI_CODING_AGENT_DIR || path.join(os.homedir(), '.local/share/huginn-pi/agent');
const env = {
  ...process.env,
  PI_CODING_AGENT_DIR: agentDir,
  PI_SUBAGENTS_PI_CODING_AGENT_PACKAGE_ROOT: path.join(sourceDir, 'node_modules/@earendil-works/pi-coding-agent'),
  PI_TELEMETRY: '0',
  BUN_ENABLE_CRASH_REPORTING: '0',
  PI_ALLOW_BROWSER_COOKIES: '0',
  FEYNMAN_ALLOW_BROWSER_COOKIES: '0',
  npm_config_cache: path.join(os.homedir(), '.cache/huginn-pi/npm'),
};
try {
  const args = process.argv.slice(2);
  const update = args[0] === 'update';
  const options = update ? {} : (await import('./node_modules/@earendil-works/pi-coding-agent/dist/cli/args.js')).parseArgs(args);
  // The Muninn extension can hydrate credentials even with built-in MCP disabled.
  if (!update && options.noMcp && options.noExtensions && !options.extensions?.length) {
    delete env.MUNINN_MCP_TOKEN;
  } else {
    await loadMuninnCredential({ env });
  }
  if (update) {
    const result = await updateProfile({ sourceDir, cacheDir: env.npm_config_cache, args: args.slice(1), env });
    process.exitCode = result.code;
  } else {
    await prepareRuntime({ agentDir, env, fetchModels: options.offline ? undefined : fetch });
    const binary = bytecodeCli(env);
    const child = binary
      ? spawn(binary, args, { env, stdio: 'inherit' })
      : spawn(process.execPath, [path.join(sourceDir, 'host-entry.mjs'), ...args], { env, stdio: 'inherit' });
    for (const signal of ['SIGINT', 'SIGTERM', 'SIGHUP']) process.on(signal, () => child.kill(signal));
    child.on('error', error => { console.error(error.message); process.exitCode = 1; });
    child.on('exit', (code, signal) => { if (signal) process.kill(process.pid, signal); else process.exitCode = code ?? 1; });
  }
} catch (error) {
  console.error(`pi-native: ${error.message}`);
  process.exitCode = 1;
}

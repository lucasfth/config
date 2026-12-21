import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { constants } from 'node:fs';
import { access, mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { promisify } from 'node:util';

const run = promisify(execFile);

test('concurrent bytecode builds for one pin both return the published bundle', async () => {
  const root = await mkdtemp(path.join(os.tmpdir(), 'huginn-bytecode-cache-'));
  try {
    const tools = path.join(root, 'bin');
    const source = path.join(root, 'source');
    await mkdir(tools);
    await mkdir(path.join(source, 'scripts'), { recursive: true });
    await writeFile(path.join(tools, 'bun'), '#!/bin/sh\necho 1.4.5\n', { mode: 0o755 });
    await writeFile(path.join(tools, 'git'), '#!/bin/sh\ncase "$3" in\n  rev-parse) echo test-pin ;;\n  archive) tar -C "$FIXTURE_SOURCE" -cf - . ;;\n  *) exit 1 ;;\nesac\n', { mode: 0o755 });
    await writeFile(path.join(source, 'scripts/smoke-test-codemode-binary.mjs'), '');
    await writeFile(path.join(source, 'scripts/build-binaries.sh'), `#!/bin/sh
set -eu
out=$5/$3
mkdir -p "$out"
printf '#!/bin/sh\\necho fixture\\n' > "$out/pi"
chmod +x "$out/pi"
touch "$HOME/$BUILD_ID.ready"
while [ ! -e "$HOME/a.ready" ] || [ ! -e "$HOME/b.ready" ]; do sleep 0.05; done
`, { mode: 0o755 });
    const build = id => run('bash', ['scripts/build-huginn-bytecode'], {
      cwd: new URL('../', import.meta.url),
      env: { ...process.env, HOME: root, PATH: `${tools}:${process.env.PATH}`, FIXTURE_SOURCE: source, BUILD_ID: id },
      timeout: 10000,
    });
    const results = await Promise.allSettled([build('a'), build('b')]);
    const binary = path.join(root, '.cache/huginn-pi/bytecode/test-pin', `pi-${process.platform}-${process.arch}`, 'pi');
    for (const result of results) {
      if (result.status === 'rejected') throw result.reason;
      assert.equal(result.value.stdout.trim().split('\n').at(-1), binary);
    }
    await access(binary, constants.X_OK);
    assert.equal((await build('cached')).stdout.trim(), binary);
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});

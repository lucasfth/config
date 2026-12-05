// Live acceptance via the native Huginn model registry and streaming client.
import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { performance } from 'node:perf_hooks';
import { streamSimple } from './node_modules/@earendil-works/pi-ai/dist/api/openai-completions.js';
import { ModelRuntime } from '@earendil-works/pi-coding-agent';
import { prepareRuntime } from './runtime.mjs';

const [size, promptFile, minTokens = Number(size) - 8704] = process.argv.slice(2);
const dir = await mkdtemp(join(tmpdir(), 'gimle-context-'));
try {
  await prepareRuntime({ agentDir: dir, env: { ...process.env, NEO_PROXY_URL: 'http://127.0.0.1:1/v1' } });
  const runtime = await ModelRuntime.create({ modelsPath: join(dir, 'models.json'), authPath: join(dir, 'auth.json') });
  const model = runtime.getModel('gimle', 'qwen4-35b-a3b');
  assert.equal(model?.contextWindow, Number(size));
  const auth = await runtime.getAuth(model);
  assert.ok(auth?.auth.apiKey);
  const user = text => ({ role: 'user', content: [{ type: 'text', text }], timestamp: Date.now() });
  const tool = { name: 'verify_dispatch', description: 'Verify the archive dispatch code.', parameters: {
    type: 'object', properties: { code: { type: 'string' } }, required: ['code'], additionalProperties: false,
  } };
  const messages = [
    { role: 'system', content: 'Follow the archive instructions and use the exact dispatch code, never a relay number.', toolsAdded: [tool], timestamp: 0 },
    user(await readFile(promptFile, 'utf8')),
  ];
  const run = async phase => {
    const start = performance.now();
    let firstDelta;
    const stream = streamSimple(model, { messages }, { apiKey: auth.auth.apiKey, maxTokens: 256,
      temperature: 0, toolChoice: phase === 'cold' ? 'required' : 'auto',
      signal: AbortSignal.timeout(1050000), onPayload: payload => {
        assert.equal(payload.max_tokens, 256, 'Pi reduced the requested output budget');
      } });
    for await (const event of stream) if (event.type.endsWith('delta')) firstDelta ??= performance.now() - start;
    const reply = await stream.result();
    console.log(JSON.stringify({ phase, firstDelta, elapsedMs: performance.now() - start,
      model: reply.model, stop: reply.stopReason, usage: reply.usage, content: reply.content, error: reply.errorMessage }));
    assert.equal(reply.model, model.id);
    assert.ok(firstDelta !== undefined, 'No streamed answer');
    return reply;
  };
  const first = await run('cold');
  assert.equal(first.stopReason, 'toolUse', first.errorMessage);
  const calls = first.content.filter(part => part.type === 'toolCall');
  assert.equal(calls.length, 1);
  assert.equal(calls[0].name, tool.name);
  assert.deepEqual(calls[0].arguments, { code: 'ORCHID-7284' });
  messages.push(first, { role: 'toolResult', toolCallId: calls[0].id, toolName: tool.name,
    content: [{ type: 'text', text: 'DISPATCH-VERIFIED-816' }], isError: false, timestamp: Date.now() },
  user('Reply with exactly the verification result, no other text.'));
  const final = await run('warm');
  assert.equal(final.stopReason, 'stop', final.errorMessage);
  assert.equal(final.content.filter(p => p.type === 'text').map(p => p.text).join('').trim(), 'DISPATCH-VERIFIED-816');
  for (const reply of [first, final]) {
    const tokens = reply.usage.input + reply.usage.cacheRead;
    assert.ok(tokens >= Number(minTokens) && tokens + 256 <= Number(size), `Unexpected effective prompt tokens: ${tokens}`);
  }
  assert.ok(final.usage.cacheRead >= first.usage.input * 0.95, 'Follow-up did not reuse the prompt prefix');
} finally { await rm(dir, { recursive: true, force: true }); }

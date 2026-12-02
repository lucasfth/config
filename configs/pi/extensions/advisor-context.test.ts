import assert from "node:assert/strict";
import test from "node:test";
import { Agent } from "@earendil-works/pi-agent-core";
import { createAssistantMessageEventStream } from "@earendil-works/pi-ai";
import { AdvisorRuntime, AdviseTool } from "pi-omplike-advisor/extensions/advisor.ts";

// Exercise the real pinned Agent reset, which retains a system message.
function makeAgent(beforeReply?: (attempt: number) => void | Promise<void>) {
  const prompts: string[][] = [];
  const cost = { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 };
  const agent = new Agent({
    initialState: {
      systemPrompt: "ADVISOR_SYSTEM_BASELINE",
      model: {
        id: "fixture", name: "Fixture", api: "openai-completions", provider: "openai",
        baseUrl: "http://127.0.0.1:9", reasoning: false, input: ["text"], cost,
        contextWindow: 100, maxTokens: 10,
      },
    },
    streamFn: async (model, { messages }) => {
      const attempt = prompts.push(messages.flatMap(message => message.role === "user"
        ? [typeof message.content === "string" ? message.content : message.content.map(part => part.type === "text" ? part.text : "").join("")]
        : []));
      await beforeReply?.(attempt);
      const stream = createAssistantMessageEventStream();
      stream.end({
        role: "assistant", content: [], api: model.api, provider: model.provider, model: model.id,
        usage: { input: 90, output: 0, cacheRead: 0, cacheWrite: 0, totalTokens: 90, cost },
        stopReason: "stop", timestamp: Date.now(),
      });
      return stream;
    },
  });
  return { agent, prompts };
}

test("advisor retains the proposal and user approval after its own context reset", async () => {
  const { agent, prompts } = makeAgent();
  const runtime = new AdvisorRuntime(agent, new AdviseTool(() => true), 0);
  const proposal = "#### User\n\nKeep AAR independent.\n\n#### Assistant\n\nProposed: /retro replaces the reserved slot; AAR remains independent. Approve?";
  runtime.push(proposal, proposal);
  assert.equal(await runtime.waitUntilSettled(1000), "settled");
  const approval = "#### User\n\ngo\n\n#### Assistant\n\nImplement the approved design.";
  runtime.push(approval, approval);
  assert.equal(await runtime.waitUntilSettled(1000), "settled");
  const replay = prompts.at(-1)![0];
  assert.ok(replay.includes(proposal), "Replay the original user scope together with the proposal");
  assert.ok(replay.includes("#### User\n\ngo"), "Preserve the actual user reply");
  const revocation = "#### User\n\nStop. I revoke my approval for /retro.";
  runtime.push(revocation, revocation);
  assert.equal(await runtime.waitUntilSettled(1000), "settled");
  const afterRevocation = prompts.at(-1)![0];
  assert.ok(afterRevocation.includes(approval));
  assert.ok(afterRevocation.indexOf(revocation) > afterRevocation.indexOf(approval), "Show revocation after the approval it supersedes");
  assert.match(afterRevocation, /later user instructions, including revocations, supersede earlier ones/i);
  assert.match(afterRevocation, /assistant proposals and advisor notes are not authorization/i);
  runtime.reset();
  runtime.push("#### User\n\nUnrelated new session");
  assert.equal(await runtime.waitUntilSettled(1000), "settled");
  assert.deepEqual(prompts.at(-1), ["### Session update", "#### User\n\nUnrelated new session"]);
  runtime.dispose();
});

test("a session reset while review is in flight discards the old Agent transcript", async () => {
  let started!: () => void;
  let release!: () => void;
  const reviewing = new Promise<void>(resolve => { started = resolve; });
  const gate = new Promise<void>(resolve => { release = resolve; });
  const { agent, prompts } = makeAgent(attempt => {
    if (attempt === 1) {
      started();
      return gate;
    }
  });
  // Prevent proactive compaction from masking a failed session reset.
  const runtime = new AdvisorRuntime(agent, new AdviseTool(() => true), 0, undefined, 95);
  runtime.push("OLD_SESSION_TOOL_PAYLOAD", "OLD_SESSION_DECISION");
  await reviewing;
  const oldReview = runtime.waitUntilSettled(1000);
  runtime.reset();
  runtime.push("NEW_SESSION");
  release();
  assert.equal(await oldReview, "aborted");
  assert.equal(await runtime.waitUntilSettled(1000), "settled");
  assert.deepEqual(prompts.at(-1), ["### Session update", "NEW_SESSION"]);
  runtime.dispose();
});

test("decision replay is bounded and preserves context on reactive overflow", async () => {
  const prompts: any[][] = [];
  let overflow = true;
  const agent = {
    state: { model: { contextWindow: 1000 }, messages: [] as any[] },
    abort() {},
    reset() { this.state.messages = []; },
    async prompt(messages: any[]) {
      prompts.push(messages);
      this.state.messages.push(...messages, { role: "assistant", stopReason: overflow ? "length" : "stop" });
      overflow = false;
    },
  };
  const runtime = new AdvisorRuntime(agent as any, new AdviseTool(() => true), 0);
  runtime.push("tool payload must not be retained", "PUBLIC_PROPOSAL");
  assert.equal(await runtime.waitUntilSettled(1000), "settled");
  const retry = prompts.at(-1)!;
  assert.match(retry[0].content[0].text, /PUBLIC_PROPOSAL/);
  assert.doesNotMatch(retry[0].content[0].text, /tool payload must not be retained/);
  assert.match(retry[1].content[0].text, /tool payload must not be retained/, "The current batch is still reviewed verbatim");
  for (let i = 0; i < 12; i++) {
    runtime.push("tool output", `PUBLIC_${i} ${"x".repeat(3000)}`);
    assert.equal(await runtime.waitUntilSettled(1000), "settled");
  }
  agent.reset();
  runtime.push("latest output");
  assert.equal(await runtime.waitUntilSettled(1000), "settled");
  const preamble = prompts.at(-1)![0].content[0].text;
  assert.ok(preamble.length < 16500);
  assert.ok(!preamble.includes("PUBLIC_PROPOSAL"));
  assert.ok(!preamble.includes("tool output"));
  assert.ok(preamble.includes("PUBLIC_11"));
  runtime.dispose();
});

test("reactive retry uses the in-flight batch's decision history, not a queued user turn", async () => {
  const prompts: any[][] = [];
  let release!: () => void;
  const overflowGate = new Promise<void>(resolve => { release = resolve; });
  const agent = {
    state: { model: { contextWindow: 1000 }, messages: [] as any[] },
    abort() {},
    reset() { this.state.messages = []; },
    async prompt(messages: any[]) {
      const attempt = prompts.push(messages);
      if (attempt === 2) await overflowGate;
      this.state.messages.push(...messages, { role: "assistant", stopReason: attempt === 2 ? "length" : "stop" });
    },
  };
  const runtime = new AdvisorRuntime(agent as any, new AdviseTool(() => true), 0);
  const proposal = "#### Assistant\n\nProposal: edit only the requested file.";
  const approval = "#### User\n\nGo ahead.";
  const revocation = "#### User\n\nDo not edit it after all.";
  runtime.push(proposal, proposal);
  assert.equal(await runtime.waitUntilSettled(1000), "settled");
  runtime.push(approval, approval);
  runtime.push(revocation, revocation);
  release();
  assert.equal(await runtime.waitUntilSettled(1000), "settled");
  assert.equal(prompts.length, 4);
  const retryPreamble = prompts[2][0].content[0].text;
  assert.ok(retryPreamble.includes(proposal));
  assert.ok(retryPreamble.includes(approval));
  assert.ok(!retryPreamble.includes(revocation), "The retry must not reorder a subsequent user turn");
  assert.equal(prompts[3][1].content[0].text, revocation);
  runtime.dispose();
});

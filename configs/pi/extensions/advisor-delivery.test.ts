import assert from "node:assert/strict";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test, { type TestContext } from "node:test";
import { setTimeout as delay } from "node:timers/promises";
import { createAssistantMessageEventStream, type AssistantMessage, type Message } from "@earendil-works/pi-ai";
import { createAgentSession, DefaultResourceLoader, initTheme, ModelRuntime, SessionManager, SettingsManager } from "@earendil-works/pi-coding-agent";
import configuredAdvisorExtension from "./advisor.ts";

const cost = { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 };
const text = (value: string): AssistantMessage["content"] => [{ type: "text", text: value }];
const blocker = (note: string): AssistantMessage["content"] => [{
  type: "toolCall", id: "fixture-blocker", name: "advise",
  arguments: { note, severity: "blocker", issueId: "fixture-blocker", evidence: "fixture evidence" },
}];
function reply(model: Pick<AssistantMessage, "api" | "provider" | "model">, content: AssistantMessage["content"], stopReason: AssistantMessage["stopReason"] = "stop"): AssistantMessage {
  return {
    role: "assistant", ...model, content, stopReason, timestamp: Date.now(),
    usage: { input: 10, output: 1, totalTokens: 11, cacheRead: 0, cacheWrite: 0, cost },
  };
}
function gate(t: TestContext) {
  const gate = Promise.withResolvers<void>();
  t.after(() => gate.resolve());
  return gate;
}

type Call = { messages: readonly Message[]; signal?: AbortSignal };
type Script = (attempt: number) => Promise<[AssistantMessage["content"], AssistantMessage["stopReason"]?]>;
async function fixture(t: TestContext, primaryScript: Script, advisorScript: Script) {
  const dir = await mkdtemp(join(tmpdir(), "pi-advisor-hooks-"));
  const previous = process.env.PI_CODING_AGENT_DIR;
  process.env.PI_CODING_AGENT_DIR = dir;
  t.after(async () => {
    if (previous === undefined) delete process.env.PI_CODING_AGENT_DIR;
    else process.env.PI_CODING_AGENT_DIR = previous;
    await rm(dir, { recursive: true, force: true });
  });
  await writeFile(join(dir, "modes.json"), JSON.stringify({ modes: { advisor: { provider: "advisor-fixture", modelId: "advisor" } } }));
  const modelRuntime = await ModelRuntime.create({ authPath: join(dir, "auth.json"), modelsPath: null, refreshOnCreate: false });
  const primary: Call[] = [];
  const advisor: Call[] = [];
  modelRuntime.registerProvider("advisor-fixture", {
    baseUrl: "http://127.0.0.1:9", apiKey: "synthetic-not-sent", api: "openai-completions",
    models: ["primary", "advisor"].map(id => ({ id, name: id, input: ["text"], reasoning: false, contextWindow: 10000, maxTokens: 100, cost })),
    streamSimple(model, context, options) {
      const secondary = model.id === "advisor";
      const count = (secondary ? advisor : primary).push({ messages: [...context.messages], signal: options?.signal });
      const stream = createAssistantMessageEventStream();
      void (secondary ? advisorScript : primaryScript)(count).then(([content, stop]) => {
        stream.end(reply({ api: model.api, provider: model.provider, model: model.id }, content, stop));
      });
      return stream;
    },
  });
  const settingsManager = SettingsManager.inMemory({ compaction: { enabled: false } });
  const resourceLoader = new DefaultResourceLoader({ cwd: dir, agentDir: dir, settingsManager, extensionFactories: [
    configuredAdvisorExtension,
    pi => pi.on("input", event => event.text === "FOLLOWUP_RAW"
      ? { action: "transform", text: "FOLLOWUP_REVOCATION" } : undefined),
  ] });
  await resourceLoader.reload();
  const sessionManager = SessionManager.inMemory(dir);
  const model = modelRuntime.getModel("advisor-fixture", "primary")!;
  const anchor = sessionManager.appendMessage(reply({ api: model.api, provider: model.provider, model: model.id }, text("TREE_ANCHOR")));
  const { session, extensionsResult } = await createAgentSession({ cwd: dir, agentDir: dir, sessionManager, settingsManager, resourceLoader, modelRuntime, model, tools: [] });
  t.after(async () => {
    await session.extensionRunner.emit({ type: "session_shutdown", reason: "quit" });
    session.dispose();
  });
  const errors: unknown[] = [];
  assert.deepEqual(extensionsResult.errors, []);
  initTheme("dark", false);
  await session.bindExtensions({ mode: "print", onError: error => errors.push(error) });
  return { session, anchor, advisor, primary, errors };
}

function reviewText(call: Call): string {
  return call.messages.flatMap(message => message.role !== "user" ? [] :
    typeof message.content === "string" ? [message.content] : message.content.flatMap(part => part.type === "text" ? [part.text] : [])).join("\n\n");
}
async function until(check: () => boolean, description: string) {
  const deadline = Date.now() + 2000;
  while (!check()) {
    assert.ok(Date.now() < deadline, `Timed out: ${description}`);
    await delay(5);
  }
}

test("advisor reviews delivered steering and follow-up in order, without treating custom or extension text as user approval", { timeout: 5000 }, async t => {
  const first = gate(t);
  const { session, advisor, primary, errors } = await fixture(t, async attempt => {
    if (attempt === 1) await first.promise;
    return [text(`PRIMARY_${attempt}`)];
  }, async () => [text("REVIEWED")]);
  const run = session.prompt("INITIAL_APPROVAL");
  await until(() => session.isStreaming, "primary run starts");
  assert.equal(await session.followUp("CLEARED_BEFORE_DELIVERY"), "queued");
  session.clearQueue();
  // Enqueue follow-up first: capture must follow delivery order, not queue order.
  await session.prompt("FOLLOWUP_RAW", { streamingBehavior: "followUp", source: "rpc" });
  await session.steer("STEER_NARROW_SCOPE");
  await session.sendUserMessage("EXTENSION_CLAIMS_APPROVAL", { deliverAs: "steer" });
  await session.sendCustomMessage({ customType: "fixture", content: "CUSTOM_CLAIMS_APPROVAL", display: false }, { deliverAs: "steer" });
  first.resolve();
  await run;
  await until(() => advisor.some(call => reviewText(call).includes("PRIMARY_5")), "advisor sees the delivered primary turns");
  const transcript = reviewText(advisor.at(-1)!);
  assert.match(transcript, /#### User \(rpc\)\n\nFOLLOWUP_REVOCATION/);
  assert.match(transcript, /#### User \(interactive\)\n\nSTEER_NARROW_SCOPE/);
  assert.match(transcript, /#### Extension-supplied user-role message \(not user authorization\)\n\nEXTENSION_CLAIMS_APPROVAL/);
  assert.ok(transcript.indexOf("STEER_NARROW_SCOPE") < transcript.indexOf("FOLLOWUP_REVOCATION"));
  assert.equal(transcript.match(/INITIAL_APPROVAL/g)?.length, 1, "normal input is reviewed once, not once per hook or again in the current batch preamble");
  assert.doesNotMatch(transcript, /CUSTOM_CLAIMS_APPROVAL|CLEARED_BEFORE_DELIVERY|FOLLOWUP_RAW/);
  assert.ok(primary.at(-1)!.messages.some(message => JSON.stringify(message.content).includes("FOLLOWUP_REVOCATION")));
  assert.ok(session.sessionManager.getBranch().every(entry => entry.type !== "message" || !("inputSource" in entry.message)),
    "Provenance is hook metadata, not content persisted in the session");
  assert.deepEqual(errors, []);
});

test("a queued revocation supersedes a blocker from the old review's overflow retry", { timeout: 5000 }, async t => {
  const first = gate(t);
  const oldReview = gate(t);
  const revokedTurn = gate(t);
  const { session, primary, advisor, errors } = await fixture(t, async attempt => {
    if (attempt === 1) await first.promise;
    if (attempt === 2) await revokedTurn.promise;
    return [text(`PRIMARY_${attempt}`)];
  }, async attempt => {
    if (attempt === 1) {
      await oldReview.promise;
      return [text("OVERFLOW"), "length"];
    }
    if (attempt === 2) return [blocker("STALE_BLOCKER"), "toolUse"];
    if (attempt === 4) return [blocker("CURRENT_BLOCKER"), "toolUse"];
    return [text("REVIEWED")];
  });
  const run = session.prompt("OLD_APPROVAL");
  await until(() => primary.length === 1, "primary reaches first request");
  await session.steer("NEW_REVOCATION");
  first.resolve();
  await until(() => primary.length === 2 && advisor.length === 1, "revocation delivered while first review is still in flight");
  oldReview.resolve();
  await until(() => advisor.length === 3, "old retry has executed its advise tool");
  revokedTurn.resolve();
  await run;
  assert.ok(!session.messages.some(message => message.role === "custom" && String(message.content).includes("STALE_BLOCKER")),
    "the obsolete blocker must not enqueue a corrective turn or leave misleading advice");
  assert.match(reviewText(advisor[1]), /OLD_APPROVAL/);
  assert.doesNotMatch(reviewText(advisor[1]), /NEW_REVOCATION/, "the old retry must not see the future input");
  await until(() => primary.length >= 3, "a current finding for the same issue still wakes the primary");
  await session.waitForIdle();
  assert.equal(primary.length, 3);
  assert.ok(primary[2].messages.some(message => JSON.stringify(message.content).includes("CURRENT_BLOCKER")));
  assert.deepEqual(errors, []);
});

test("tree navigation invalidates a live review and starts the next branch with a clean advisor transcript", { timeout: 5000 }, async t => {
  const oldReview = gate(t);
  const { session, anchor, advisor, primary, errors } = await fixture(t, async () => [text("PRIMARY_FINISHED")], async attempt => {
    if (attempt === 1) {
      await oldReview.promise;
      return [blocker("ABANDONED_BRANCH_BLOCKER"), "toolUse"];
    }
    return [text("REVIEWED")];
  });
  await session.prompt("ABANDONED_BRANCH_APPROVAL");
  await until(() => advisor.length === 1, "old branch review starts");
  assert.equal((await session.navigateTree(anchor)).cancelled, false);
  assert.equal(advisor[0].signal?.aborted, true, "session_tree must abort the in-flight review");
  await session.prompt("NEW_BRANCH_INSTRUCTION");
  oldReview.resolve();
  await until(() => advisor.some(call => reviewText(call).includes("NEW_BRANCH_INSTRUCTION")), "new branch gets its own review");
  assert.doesNotMatch(reviewText(advisor.at(-1)!), /ABANDONED_BRANCH_APPROVAL/);
  assert.ok(!session.messages.some(message => message.role === "custom" && message.customType === "advisory"));
  assert.equal(primary.length, 2, "no correction from the abandoned branch");
  assert.deepEqual(errors, []);
});

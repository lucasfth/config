import assert from "node:assert/strict";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test, { type TestContext } from "node:test";
import { setTimeout as delay } from "node:timers/promises";
import { createAssistantMessageEventStream, type AssistantMessage, type Message } from "@earendil-works/pi-ai";
import { createAgentSession, DefaultResourceLoader, initTheme, ModelRuntime, SessionManager, SettingsManager, type AgentSession } from "@earendil-works/pi-coding-agent";
import configuredAdvisorExtension from "./advisor.ts";

const cost = { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 };
const text = (value: string): AssistantMessage["content"] => [{ type: "text", text: value }];
const blocker = (note: string): AssistantMessage["content"] => [{
  type: "toolCall", id: `fixture-${note}`, name: "advise",
  arguments: { note, severity: "blocker", issueId: note, evidence: "fixture evidence" },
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
type Script = (attempt: number, call: Call) => Promise<[AssistantMessage["content"], AssistantMessage["stopReason"]?]>;
let turnStartHook: (() => Promise<void>) | undefined;
let messageStartHook: ((message: unknown) => Promise<void>) | undefined;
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
      const call = { messages: [...context.messages], signal: options?.signal };
      const count = (secondary ? advisor : primary).push(call);
      const stream = createAssistantMessageEventStream();
      void (secondary ? advisorScript : primaryScript)(count, call).then(([content, stop]) => {
        stream.end(reply({ api: model.api, provider: model.provider, model: model.id }, content, stop));
      });
      return stream;
    },
  });
  // Match Huginn's native host: one drain can contain several queued messages.
  const settingsManager = SettingsManager.inMemory({ compaction: { enabled: false }, steeringMode: "all", followUpMode: "all" });
  const resourceLoader = new DefaultResourceLoader({ cwd: dir, agentDir: dir, settingsManager, extensionFactories: [
    configuredAdvisorExtension,
    pi => pi.on("turn_start", async () => { await turnStartHook?.(); }),
    pi => pi.on("message_start", async event => { await messageStartHook?.(event.message); }),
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

const contains = (call: Call, value: string) => call.messages.some(message => JSON.stringify(message.content).includes(value));
const hasAdvice = (session: AgentSession, note: string) =>
  session.messages.some(message => message.role === "custom" && String(message.content).includes(note));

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
  await until(() => advisor.some(call => reviewText(call).includes("PRIMARY_3")), "advisor sees the delivered primary turns");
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

for (const mode of ["steer", "followUp"] as const) test(`already queued ${mode} wins over a blocker before the next provider request`, { timeout: 5000 }, async t => {
  const oldReview = gate(t);
  const ongoing = gate(t);
  const { session, primary, advisor, errors } = await fixture(t, async attempt => {
    if (attempt === 2) await ongoing.promise;
    return [text(`PRIMARY_${attempt}`)];
  }, async (attempt, call) => {
    if (attempt === 1) {
      await oldReview.promise;
      return [blocker("QUEUED_STALE_BLOCKER"), "toolUse"];
    }
    if (reviewText(call).includes("QUEUED_REVOCATION") &&
        !contains(call, "FRESH_BLOCKER_AFTER_REVOCATION")) {
      return [blocker("FRESH_BLOCKER_AFTER_REVOCATION"), "toolUse"];
    }
    return [text("REVIEWED")];
  });
  await session.prompt("INITIAL_APPROVAL");
  // Start the next model request without delivering new user-role content, so
  // the old review is still current until the queued revocation is consumed.
  await until(() => advisor.length === 1, "old review starts");
  const run = session.sendCustomMessage({ customType: "fixture", display: false, content: "Keep working" }, { triggerTurn: true });
  await until(() => primary.length === 2, "primary stays busy");
  await session.prompt("QUEUED_REVOCATION", { streamingBehavior: mode });
  oldReview.resolve();
  await until(() => advisor.length >= 2, "old advise tool has returned while input is queued");
  ongoing.resolve();
  await run;
  assert.ok(contains(primary[2], "QUEUED_REVOCATION"), "no advisory-only request ahead of queued input");
  assert.ok(primary.every(call => !contains(call, "QUEUED_STALE_BLOCKER")), "stale advisory must never enter a provider request");
  assert.ok(!hasAdvice(session, "QUEUED_STALE_BLOCKER"));
  await until(() => primary.some(call => contains(call, "FRESH_BLOCKER_AFTER_REVOCATION")), "fresh review can still deliver a blocker");
  await session.waitForIdle();
  assert.equal(primary.length, 4);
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

for (const cancel of [false, true]) test(`advisor cannot wake the primary during /tree summarization (cancel=${cancel})`, { timeout: 5000 }, async t => {
  const summary = gate(t);
  const oldReview = gate(t);
  const { session, primary, advisor, anchor, errors } = await fixture(t, async (attempt, call) => {
    if (attempt === 2) {
      await summary.promise;
      if (call.signal?.aborted) return [[], "aborted"];
      return [text("BRANCH_SUMMARY")];
    }
    return [text(`PRIMARY_${attempt}`)];
  }, async (attempt, call) => {
    if (attempt === 1) {
      await oldReview.promise;
      return [blocker("BLOCKER_DURING_TREE"), "toolUse"];
    }
    if (reviewText(call).includes("AFTER_TREE") && !contains(call, "BLOCKER_AFTER_TREE")) {
      return [blocker("BLOCKER_AFTER_TREE"), "toolUse"];
    }
    return [text("REVIEWED")];
  });
  await session.prompt("ORIGINAL_BRANCH");
  await until(() => advisor.length === 1, "old branch review starts");
  const originalLeaf = session.sessionManager.getLeafId();
  const navigation = session.navigateTree(anchor, { summarize: true });
  await until(() => primary.length === 2, "tree reaches the actual summarizer");
  oldReview.resolve();
  await until(() => advisor.length >= 2, "old advise tool runs during summarization");
  assert.equal(primary.length, 2, "no corrective provider call while navigation is pending");
  assert.equal(session.isStreaming, false, "no primary wakeup while navigation is pending");
  assert.ok(!hasAdvice(session, "BLOCKER_DURING_TREE"));
  if (cancel) session.abortBranchSummary();
  summary.resolve();
  const result = await navigation;
  assert.equal(result.cancelled, cancel);
  assert.equal(session.sessionManager.getLeafId() === originalLeaf, cancel);
  if (!cancel) assert.match(result.summaryEntry?.summary ?? "", /BRANCH_SUMMARY$/);
  await session.prompt("AFTER_TREE");
  await until(() => primary.some(call => contains(call, "BLOCKER_AFTER_TREE")), "new review can still wake the primary");
  await session.waitForIdle();
  assert.equal(primary.length, 4);
  assert.ok(primary.every(call => !contains(call, "BLOCKER_DURING_TREE")));
  assert.equal(contains(primary[2], "ORIGINAL_BRANCH"), cancel);
  assert.deepEqual(errors, []);
});

test("advice dropped before the primary sees it does not suppress a later valid finding for the same issue", { timeout: 5000 }, async t => {
  const first = gate(t);
  const oldReview = gate(t);
  const revokedTurn = gate(t);
  const sameIssue = (note: string): AssistantMessage["content"] => [{
    type: "toolCall", id: `fixture-${note}`, name: "advise",
    arguments: { note, severity: "blocker", issueId: "SAME_ISSUE", evidence: "same evidence" },
  }];
  const { session, primary, advisor, errors } = await fixture(t, async attempt => {
    if (attempt === 1) await first.promise;
    if (attempt === 2) await revokedTurn.promise;
    return [text(`PRIMARY_${attempt}`)];
  }, async attempt => {
    if (attempt === 1) {
      await oldReview.promise;
      return [text("OVERFLOW"), "length"];
    }
    if (attempt === 2) return [sameIssue("DROPPED_SAME_ISSUE"), "toolUse"];
    if (attempt === 4) return [sameIssue("FRESH_SAME_ISSUE"), "toolUse"];
    return [text("REVIEWED")];
  });
  const run = session.prompt("OLD_APPROVAL");
  await until(() => primary.length === 1, "primary reaches first request");
  await session.steer("NEW_REVOCATION");
  first.resolve();
  await until(() => primary.length === 2 && advisor.length === 1, "revocation delivered while first review is in flight");
  oldReview.resolve();
  await until(() => advisor.length === 3, "old retry has executed its advise tool");
  revokedTurn.resolve();
  await run;
  assert.ok(!hasAdvice(session, "DROPPED_SAME_ISSUE"));
  await until(() => primary.some(call => contains(call, "FRESH_SAME_ISSUE")), "same-issue finding is delivered after the dropped one");
  await session.waitForIdle();
  assert.deepEqual(errors, []);
});

test("a blocker already drained for the next turn yields to a revocation queued during turn preparation", { timeout: 5000 }, async t => {
  const oldReview = gate(t);
  const ongoing = gate(t);
  const preparing = gate(t);
  const { session, primary, advisor, errors } = await fixture(t, async attempt => {
    if (attempt === 2) await ongoing.promise;
    return [text(`PRIMARY_${attempt}`)];
  }, async attempt => {
    if (attempt === 1) {
      await oldReview.promise;
      return [blocker("DRAINED_STALE_BLOCKER"), "toolUse"];
    }
    return [text("REVIEWED")];
  });
  const agent = session.agent as unknown as { prepareNextTurnWithContext: (turn: unknown, signal?: AbortSignal) => Promise<unknown> };
  const prepare = agent.prepareNextTurnWithContext.bind(agent);
  let holdPreparation = false;
  let preparationEntered = false;
  agent.prepareNextTurnWithContext = async (turn, signal) => {
    if (holdPreparation) { preparationEntered = true; await preparing.promise; }
    return prepare(turn, signal);
  };
  await session.prompt("INITIAL_APPROVAL");
  await until(() => advisor.length === 1, "old review starts");
  const run = session.sendCustomMessage({ customType: "fixture", display: false, content: "Keep working" }, { triggerTurn: true });
  await until(() => primary.length === 2, "primary stays busy");
  oldReview.resolve();
  await until(() => advisor.length >= 2, "blocker is queued while nothing newer exists");
  holdPreparation = true;
  ongoing.resolve();
  await until(() => preparationEntered, "blocker has been drained and the next turn is preparing");
  await session.steer("LATE_REVOCATION");
  preparing.resolve();
  await run;
  await session.waitForIdle();
  assert.ok(primary.some(call => contains(call, "LATE_REVOCATION")));
  assert.ok(primary.every(call => !contains(call, "DRAINED_STALE_BLOCKER")), "drained stale advisory must not reach a provider request");
  assert.ok(!hasAdvice(session, "DRAINED_STALE_BLOCKER"));
  assert.deepEqual(errors, []);
});

test("clearing queued advice releases its dedupe key so the same issue can be raised again", { timeout: 5000 }, async t => {
  let repeated = false;
  const oldReview = gate(t);
  const ongoing = gate(t);
  const { session, primary, advisor, errors } = await fixture(t, async attempt => {
    if (attempt === 2) await ongoing.promise;
    return [text(`PRIMARY_${attempt}`)];
  }, async (attempt, call) => {
    if (attempt === 1) {
      await oldReview.promise;
      return [blocker("CLEARED_BLOCKER"), "toolUse"];
    }
    if (reviewText(call).includes("SECOND_TURN") && !repeated) { repeated = true; return [blocker("CLEARED_BLOCKER"), "toolUse"]; }
    return [text("REVIEWED")];
  });
  await session.prompt("INITIAL_APPROVAL");
  await until(() => advisor.length === 1, "old review starts");
  const run = session.sendCustomMessage({ customType: "fixture", display: false, content: "Keep working" }, { triggerTurn: true });
  await until(() => primary.length === 2, "primary stays busy");
  oldReview.resolve();
  await until(() => advisor.length >= 2, "blocker is queued");
  session.clearQueue();
  ongoing.resolve();
  await run;
  assert.ok(primary.every(call => !contains(call, "CLEARED_BLOCKER")), "cleared advice must not reach the primary");
  await session.prompt("SECOND_TURN");
  await until(() => primary.some(call => contains(call, "CLEARED_BLOCKER")), "same issue is delivered after the clear");
  await session.waitForIdle();
  assert.deepEqual(errors, []);
});

test("a blocker drained for the next turn yields to a revocation queued during an async turn_start hook", { timeout: 5000 }, async t => {
  const oldReview = gate(t);
  const ongoing = gate(t);
  const hookGate = gate(t);
  t.after(() => { turnStartHook = undefined; });
  const { session, primary, advisor, errors } = await fixture(t, async attempt => {
    if (attempt === 2) await ongoing.promise;
    return [text(`PRIMARY_${attempt}`)];
  }, async attempt => {
    if (attempt === 1) {
      await oldReview.promise;
      return [blocker("HOOK_STALE_BLOCKER"), "toolUse"];
    }
    return [text("REVIEWED")];
  });
  await session.prompt("INITIAL_APPROVAL");
  await until(() => advisor.length === 1, "old review starts");
  const run = session.sendCustomMessage({ customType: "fixture", display: false, content: "Keep working" }, { triggerTurn: true });
  await until(() => primary.length === 2, "primary stays busy");
  oldReview.resolve();
  await until(() => advisor.length >= 2, "blocker is queued");
  let hookEntered = false;
  turnStartHook = async () => { hookEntered = true; await hookGate.promise; };
  ongoing.resolve();
  await until(() => hookEntered, "turn_start hook is pending with the blocker drained");
  await session.steer("HOOK_REVOCATION");
  hookGate.resolve();
  await run;
  await session.waitForIdle();
  assert.ok(primary.some(call => contains(call, "HOOK_REVOCATION")));
  assert.ok(primary.every(call => !contains(call, "HOOK_STALE_BLOCKER")), "stale advisory must not reach a provider request");
  assert.ok(primary.every(call => !contains(call, "Keep working") || contains(call, "HOOK_REVOCATION") || primary.indexOf(call) < 2),
    "no request may follow the dropped blocker without the revocation");
  assert.equal(primary.length, 3, "exactly one request follows the dropped blocker");
  assert.deepEqual(errors, []);
});

test("a blocker behind another drained message is rechecked after that message's lifecycle hook", { timeout: 5000 }, async t => {
  const oldReview = gate(t);
  const ongoing = gate(t);
  const hookGate = gate(t);
  const { session, primary, advisor, errors } = await fixture(t, async attempt => {
    if (attempt === 2) await ongoing.promise;
    return [text(`PRIMARY_${attempt}`)];
  }, async attempt => {
    if (attempt === 1) {
      await oldReview.promise;
      return [blocker("BATCH_STALE_BLOCKER"), "toolUse"];
    }
    return [text("REVIEWED")];
  });
  await session.prompt("INITIAL_APPROVAL");
  await until(() => advisor.length === 1, "old review starts");
  const run = session.sendCustomMessage({ customType: "fixture", display: false, content: "Keep working" }, { triggerTurn: true });
  await until(() => primary.length === 2, "primary stays busy");
  await session.sendCustomMessage({ customType: "fixture", display: false, content: "ORDINARY_BEFORE_BLOCKER" }, { deliverAs: "steer" });
  oldReview.resolve();
  await until(() => advisor.length >= 2, "blocker queued behind the ordinary message");
  let hookEntered = false;
  messageStartHook = async message => {
    if (JSON.stringify(message).includes("ORDINARY_BEFORE_BLOCKER")) { hookEntered = true; await hookGate.promise; }
  };
  t.after(() => { messageStartHook = undefined; });
  ongoing.resolve();
  await until(() => hookEntered, "ordinary message hook is pending with the blocker already drained");
  await session.steer("BATCH_REVOCATION");
  hookGate.resolve();
  await run;
  await session.waitForIdle();
  assert.ok(primary.every(call => !contains(call, "BATCH_STALE_BLOCKER")), "stale advisory must not reach a provider request");
  assert.ok(contains(primary[2], "BATCH_REVOCATION"), "the request after the dropped blocker carries the revocation");
  assert.deepEqual(errors, []);
});

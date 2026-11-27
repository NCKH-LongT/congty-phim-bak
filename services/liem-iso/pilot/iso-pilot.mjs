import http from "node:http";
import assert from "node:assert/strict";

const steps = [
  ["brief", "production.producer", "An", []],
  ["story", "writing.story", "Minh", ["brief"]],
  ["episode", "writing.episode", "Linh", ["story"]],
  ["shots", "writing.shots", "Khôi", ["episode"]],
  ["character", "art.character", "Vy", ["story"]],
  ["props", "art.environment", "Sơn", ["story"]],
  ["prompt", "integration.prompt", "Mai", ["shots", "character", "props"]],
  ["take", "shooting.take", "Hải", ["prompt"]],
  ["edit", "post.edit", "Thảo", ["take"]],
  ["music", "post.music", "Nam", ["take"]],
  ["qc", "post.qc", "Quân", ["edit", "music"]]
];
const roster = new Map(steps.map(([, role, person]) => [role, person]));
const receipts = new Map();
const runs = new Map();
let paused = false;
const tenant = "liem-studio-pilot";

function advance(run) {
  for (const [step, role, , dependencies] of steps) {
    if (run.done[step] || dependencies.some(dep => !run.done[dep])) continue;
    if (step === "take" && !run.approved) return "waiting_approval";
    const assignee = roster.get(role);
    if (!assignee) return "waiting_assignment";
    run.done[step] = { role, assignee, artifact: `mock:${step}` };
  }
  return "completed";
}

function processEvent(event) {
  if (event.companyId !== tenant || event.revision !== 1) {
    return { state: "scope_rejected" };
  }
  if (typeof event.eventId !== "string" || !event.eventId) {
    return { state: "event_id_required" };
  }
  const signature = JSON.stringify(Object.keys(event).sort().map(key => [key, event[key]]));
  const previous = receipts.get(event.eventId);
  if (previous) {
    return previous.signature === signature
      ? previous.result
      : { state: "event_conflict" };
  }
  const result = applyEvent(event);
  // A maintenance response is retriable with the original event ID.
  if (result.state !== "paused") {
    receipts.set(event.eventId, { signature, result });
  }
  return result;
}

function applyEvent(event) {
  if (event.type === "set_pause" && typeof event.paused === "boolean") {
    paused = event.paused;
    return { state: paused ? "maintenance" : "open" };
  }
  if (event.type === "set_assignee" && roster.has(event.role)
      && (event.assignee === null || typeof event.assignee === "string")) {
    roster.set(event.role, event.assignee);
    return { state: "assignment_updated" };
  }
  if (paused) return { state: "paused" };
  if (typeof event.runId !== "string" || !event.runId) {
    return { state: "run_id_required" };
  }
  let run = runs.get(event.runId);
  if (event.type === "start") {
    if (run) return { state: "run_exists" };
    run = { done: {}, approved: false, rejected: false };
    runs.set(event.runId, run);
  } else {
    if (!run || run.rejected || run.done.qc) return { state: "run_unavailable" };
    if (event.type === "approve_prompt" && run.done.prompt) run.approved = true;
    else if (event.type === "reject_prompt" && run.done.prompt && !run.approved) {
      run.rejected = true;
      return { state: "rejected", completedSteps: Object.keys(run.done) };
    } else if (event.type !== "continue") return { state: "transition_rejected" };
  }
  const state = advance(run);
  return { state, completedSteps: Object.keys(run.done), take: run.done.take ?? null };
}

if (process.argv[2] === "test") {
  const target = process.argv[3];
  const prefix = `fixture-${Date.now()}`;
  const headers = { "content-type": "application/json" };
  if (process.env.ISO_PILOT_TEST_TOKEN) {
    headers["x-iso-pilot-token"] = process.env.ISO_PILOT_TEST_TOKEN;
  }
  const send = async (id, event, run = "primary") => {
    const input = {
      companyId: tenant, revision: 1, eventId: `${prefix}-${id}`,
      runId: `${prefix}-${run}`, ...event
    };
    if (!target) return processEvent(input);
    const response = await fetch(target, {
      method: "POST", headers, body: JSON.stringify(input)
    });
    assert.equal(response.status, 200);
    return response.json();
  };
  assert.equal((await send("tenant", { type: "start", companyId: "foreign" })).state, "scope_rejected");
  assert.equal((await send("rev", { type: "start", revision: 2 })).state, "scope_rejected");
  assert.equal((await send("stop", { type: "set_pause", paused: true })).state, "maintenance");
  assert.equal((await send("start", { type: "start" })).state, "paused");
  assert.equal((await send("resume", { type: "set_pause", paused: false })).state, "open");
  const started = await send("start", { type: "start" });
  assert.equal(started.state, "waiting_approval");
  assert.equal(started.take, null);
  assert.equal(started.completedSteps.length, 7);
  assert.deepEqual(await send("start", { type: "start" }), started);
  assert.equal((await send("start", { type: "continue" })).state, "event_conflict");
  assert.equal((await send("vacate", {
    type: "set_assignee", role: "shooting.take", assignee: null
  })).state, "assignment_updated");
  assert.equal((await send("approve", { type: "approve_prompt" })).state, "waiting_assignment");
  assert.equal((await send("replace", {
    type: "set_assignee", role: "shooting.take", assignee: "Hải mới (fixture)"
  })).state, "assignment_updated");
  const completed = await send("continue", { type: "continue" });
  assert.equal(completed.state, "completed");
  assert.equal(completed.take.assignee, "Hải mới (fixture)");
  assert.equal(completed.completedSteps.length, 11);
  assert.deepEqual(await send("continue", { type: "continue" }), completed);
  await send("start-reject", { type: "start" }, "alternate");
  const rejected = await send("reject", { type: "reject_prompt" }, "alternate");
  assert.equal(rejected.state, "rejected");
  assert.equal(rejected.completedSteps.includes("take"), false);
  console.log("PASS: scope, pause/resume, idempotency, approval/rejection, reassignment, 11 steps");
} else {
  const token = process.env.ISO_PILOT_CALLBACK_TOKEN;
  if (!token) throw new Error("Set ISO_PILOT_CALLBACK_TOKEN");
  http.createServer(async (request, response) => {
    const reply = (status, body) => {
      response.writeHead(status, { "content-type": "application/json" });
      response.end(JSON.stringify(body));
    };
    if (request.method !== "POST" || request.url !== "/pilot/events") {
      return reply(404, { state: "not_found" });
    }
    if (request.headers["x-iso-pilot-callback"] !== token) {
      return reply(401, { state: "unauthorized" });
    }
    let body = "";
    try {
      request.setEncoding("utf8");
      for await (const chunk of request) {
        body += chunk;
        if (Buffer.byteLength(body, "utf8") > 16 * 1024) {
          return reply(413, { state: "payload_too_large" });
        }
      }
      const event = JSON.parse(body);
      if (!event || Array.isArray(event) || typeof event !== "object") throw new Error("invalid event");
      reply(200, processEvent(event));
    } catch {
      reply(400, { state: "invalid_payload" });
    }
  }).listen(8099, process.env.ISO_PILOT_HOST || "127.0.0.1");
}

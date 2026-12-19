import { act, StrictMode } from "react";
import { createRoot } from "react-dom/client";
import OfferingPolicySettings, { type ActivePublicationPolicy } from "../src/components/OfferingPolicySettings";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

function assert(value: unknown, text: string): asserts value { if (!value) throw new Error(text); }
async function waitFor(text: string, check: () => unknown) {
  const deadline = Date.now() + 5000;
  while (!check()) {
    if (Date.now() > deadline) throw new Error(`Timed out: ${text}`);
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
  }
}
function button(text: string) {
  const match = Array.from(document.querySelectorAll("button")).find((item) => item.textContent?.trim() === text);
  assert(match, `Missing button: ${text}`); return match;
}
function field(text: string) {
  const label = Array.from(document.querySelectorAll("label")).find((item) => item.textContent?.trim().startsWith(text));
  const match = label?.querySelector("input, textarea") as HTMLInputElement | HTMLTextAreaElement | null;
  assert(match, `Missing field: ${text}`); return match;
}
async function enter(text: string, value: string) {
  const input = field(text);
  const prototype = input instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(prototype, "value")?.set;
  assert(setter, "Missing setter");
  await act(async () => { setter.call(input, value); input.dispatchEvent(new Event("input", { bubbles: true })); });
}
async function click(text: string) { await act(async () => button(text).click()); }
function policy(id = "policy-a"): ActivePublicationPolicy {
  return { id, version: id, created_at: "2026-11-13T20:00:00Z", rules: {
    amount_basis: "proposed_asset_units", min_share_bps: 100, max_share_bps: 9000, min_duration_months: 1, max_duration_months: 60,
    min_funding_target: "100", max_funding_maximum: "10000", min_deadline_hours: 24, max_deadline_hours: 720, allowed_payment_labels: ["TEST-STABLE"],
  } };
}
type State = {
  posts: Array<{ expected_policy_id: string | null; version: string; rules: Record<string, unknown> }>;
  setPostStatus: (status: number) => void;
  setActive: (value: ActivePublicationPolicy) => void;
  setGetStatus: (status: number) => void;
  holdPost: () => void;
  held: () => boolean;
  release: () => void;
  settled: () => boolean;
  releaseFirstGet: () => void;
  switchAdmin: () => Promise<void>;
};
async function harness(test: (state: State) => Promise<void>, options: { active?: ActivePublicationPolicy; getStatus?: number; slowFirstGet?: boolean } = {}) {
  const root = createRoot(document.getElementById("root")!);
  const original = window.fetch;
  const posts: State["posts"] = [];
  let current = options.active ?? null;
  let getStatus = options.getStatus ?? 200;
  let postStatus = 200;
  let hold = false;
  let release: (() => void) | undefined;
  let releaseFirst: (() => void) | undefined;
  let postSettled = false;
  let gets = 0;
  window.fetch = async (_input, config) => {
    if (config?.method === "POST") {
      const body = JSON.parse(String(config.body)) as State["posts"][number]; posts.push(body);
      if (hold) await new Promise<void>((resolve) => { release = resolve; });
      postSettled = true;
      if (postStatus !== 200) return Response.json({ detail: "Policy changed; reload before updating" }, { status: postStatus });
      current = { id: "policy-created", version: body.version, rules: body.rules as unknown as ActivePublicationPolicy["rules"], created_at: "2026-11-13T20:00:00Z" };
      return Response.json(current, { status: 201 });
    }
    gets++;
    const captured = current;
    if (options.slowFirstGet && gets === 1) await new Promise<void>((resolve) => { releaseFirst = resolve; });
    if (getStatus !== 200) return Response.json({ detail: "Unavailable" }, { status: getStatus });
    const second = new Headers(config?.headers).get("Authorization") === "Bearer unit-second";
    return Response.json({ active_policy: second ? policy("new-admin-policy") : captured });
  };
  try {
    await act(async () => { root.render(<StrictMode><OfferingPolicySettings key="first" actorId="admin" accessToken="unit-first" /></StrictMode>); });
    await waitFor("initial policy request", () => !document.body.textContent?.includes("Loading publication policy..."));
    await test({ posts, setPostStatus: (value) => { postStatus = value; }, setActive: (value) => { current = value; }, setGetStatus: (value) => { getStatus = value; },
      holdPost: () => { hold = true; }, held: () => Boolean(release), release: () => release?.(), settled: () => postSettled, releaseFirstGet: () => releaseFirst?.(),
      switchAdmin: async () => { await act(async () => { root.render(<StrictMode><OfferingPolicySettings key="second" actorId="second-admin" accessToken="unit-second" /></StrictMode>); }); await waitFor("new session policy", () => document.body.textContent?.includes("Active version: new-admin-policy")); },
    });
  } finally {
    release?.(); releaseFirst?.(); await act(async () => root.unmount()); window.fetch = original;
  }
}
async function fillPolicy() {
  await enter("New policy version label", "policy-v1");
  await enter("Minimum offered profit share", "100"); await enter("Maximum offered profit share", "9000");
  await enter("Minimum rights duration", "1"); await enter("Maximum rights duration", "60");
  await enter("Minimum funding target", "123.123456789123456789"); await enter("Maximum raise", "10000");
  await enter("Minimum time to deadline", "24"); await enter("Maximum time to deadline", "720");
  await enter("Allowed proposed payment labels", "TEST-STABLE\nOTHER-TEST-STABLE");
}

const checks: Array<[string, () => Promise<void>]> = [
  ["policy has no defaults and activation preserves exact limits", () => harness(async ({ posts }) => {
    assert(field("Minimum funding target").value === "", "Business limits were defaulted");
    await click("Activate publication policy"); assert(posts.length === 0, "Incomplete limits were sent");
    await fillPolicy();
    await act(async () => { const activate = button("Activate publication policy"); activate.click(); activate.click(); });
    await waitFor("active policy", () => document.body.textContent?.includes("Policy policy-v1 is active."));
    assert(Number(posts.length) === 1 && posts[0].expected_policy_id === null, "Activation duplicated or used wrong base");
    assert(posts[0].rules.min_funding_target === "123.123456789123456789" && posts[0].rules.amount_basis === "proposed_asset_units", "Limit precision or units lost");
  })],
  ["conflict refresh keeps edits and binds the latest active version", () => harness(async ({ setActive, setPostStatus, posts }) => {
    await enter("New policy version label", "replacement"); await enter("Minimum funding target", "200"); setPostStatus(409);
    await click("Activate publication policy"); await waitFor("conflict", () => document.body.textContent?.includes("The active policy changed"));
    assert(field("Minimum funding target").value === "200", "Conflict discarded limits");
    setActive(policy("remote-policy")); setPostStatus(200); await click("Refresh active version and keep edits");
    await waitFor("fresh policy", () => document.body.textContent?.includes("Active version: remote-policy"));
    assert(field("New policy version label").value === "replacement" && field("Minimum funding target").value === "200", "Refresh overwrote edits");
    await click("Activate publication policy"); await waitFor("second activation", () => posts.length === 2);
    assert(posts[1].expected_policy_id === "remote-policy", "Did not rebase to current policy");
  }, { active: policy() })],
  ["failed initial read blocks activation until retry", () => harness(async ({ setGetStatus }) => {
    assert(button("Activate publication policy").disabled, "Unknown active version allowed a write");
    setGetStatus(200); await click("Refresh active version and keep edits"); await waitFor("retry succeeded", () => !button("Activate publication policy").disabled);
  }, { getStatus: 500 })],
  ["revoked access clears policy controls", () => harness(async ({ setPostStatus }) => {
    await enter("New policy version label", "replacement"); setPostStatus(403); await click("Activate publication policy");
    await waitFor("access denied", () => document.body.textContent?.includes("Policy access is no longer available"));
    assert(!document.querySelector("form"), "Policy controls retained after denial");
  }, { active: policy() })],
  ["late activation response cannot populate another admin session", () => harness(async ({ holdPost, held, release, settled, switchAdmin }) => {
    await enter("New policy version label", "old-session-write"); holdPost(); await click("Activate publication policy"); await waitFor("pending activation", held);
    await switchAdmin(); await act(async () => release()); await waitFor("old write settled", settled);
    assert(document.body.textContent?.includes("Active version: new-admin-policy") && !document.body.textContent?.includes("old-session-write is active"), "Old activation leaked into new session");
  }, { active: policy() })],
  ["StrictMode stale initial response does not replace edits", () => harness(async ({ releaseFirstGet }) => {
    await enter("New policy version label", "my-unsaved-policy"); await act(async () => releaseFirstGet());
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 30)); });
    assert(field("New policy version label").value === "my-unsaved-policy", "Stale initial read replaced edits");
  }, { active: policy(), slowFirstGet: true })],
];

const results: Array<{ name: string; passed: boolean; error?: string }> = [];
for (const [name, check] of checks) {
  try { await check(); results.push({ name, passed: true }); }
  catch (error) { results.push({ name, passed: false, error: error instanceof Error ? error.message : String(error) }); }
}
document.getElementById("results")!.textContent = JSON.stringify({ passed: results.filter((item) => item.passed).length, total: results.length, results }, null, 2);

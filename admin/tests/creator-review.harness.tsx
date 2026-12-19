import { act } from "react";
import { createRoot } from "react-dom/client";
import CreatorReviewQueue, { type CreatorReview } from "../src/components/CreatorReviewQueue";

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
function control(text: string) {
  const label = Array.from(document.querySelectorAll("label")).find((item) => item.textContent?.trim().startsWith(text));
  const match = label?.querySelector("textarea, input") as HTMLInputElement | HTMLTextAreaElement | null;
  assert(match, `Missing control: ${text}`); return match;
}
async function enter(text: string, value: string) {
  const input = control(text);
  const prototype = input instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(prototype, "value")?.set;
  assert(setter, "Missing value setter");
  await act(async () => { setter.call(input, value); input.dispatchEvent(new Event("input", { bubbles: true })); });
}
async function click(text: string) { await act(async () => { button(text).click(); }); }
async function check(text: string) { await act(async () => { control(text).click(); }); }

function application(type: "individual" | "business" = "individual"): CreatorReview {
  return {
    id: "review-1", applicant_id: "creator", applicant_type: type, display_name: "First creator",
    business_name: type === "business" ? "Content Studio" : null, representative_role: type === "business" ? "Owner" : null,
    creator_summary: "Experienced creator", audience_summary: "Established audience", sample_content_title: "New video",
    sample_content_summary: "Planned content", content_reference: null, rights_statement: "Creator controls the relevant rights",
    status: "submitted", version: 2, feedback: "", review_notes: "", business_identity_notes: "", representative_authority_notes: "",
    kyc_clear: true, content_rights_checked: false, business_identity_checked: false, representative_authority_checked: false,
    submitted_at: "2026-11-13T12:00:00Z", reviewed_at: null,
    events: [{ id: "event-1", actor_id: "creator", event_type: "submitted", version: 2, created_at: "2026-11-13T12:00:00Z" }],
  };
}

type Harness = {
  item: CreatorReview;
  posts: Record<string, unknown>[];
  responseStatus: (value: number) => void;
  holdReview: () => void;
  held: () => boolean;
  release: () => void;
  settled: () => boolean;
  switchAdmin: () => Promise<void>;
};

async function withHarness(test: (state: Harness) => Promise<void>, item = application(), actorId = "admin") {
  const root = createRoot(document.getElementById("root")!);
  const originalFetch = window.fetch;
  const posts: Record<string, unknown>[] = [];
  let status = 200;
  let holding = false;
  let release: (() => void) | undefined;
  let settled = false;
  const second = { ...application(), id: "review-2", display_name: "Second creator" };
  window.fetch = async (input, options) => {
    const url = String(input);
    const current = new Headers(options?.headers).get("Authorization") === "Bearer unit-second" ? second : item;
    if (options?.method === "POST") {
      const body = JSON.parse(String(options.body)) as Record<string, unknown>;
      posts.push(body);
      if (holding) await new Promise<void>((resolve) => { release = resolve; });
      settled = true;
      if (status !== 200) return Response.json({ detail: "Review cannot proceed" }, { status });
      Object.assign(current, body, { status: body.decision, version: current.version + 1 });
      return Response.json(current);
    }
    if (url.includes("?")) return Response.json({ items: [current], total: 1 });
    return Response.json(current);
  };
  try {
    await act(async () => { root.render(<CreatorReviewQueue key="first" actorId={actorId} accessToken="unit-first" />); });
    await waitFor("queue item", () => document.querySelector(".application-list button"));
    await act(async () => { (document.querySelector(".application-list button") as HTMLButtonElement).click(); });
    await waitFor("review detail", () => document.querySelector(".review-detail"));
    await test({ item, posts, responseStatus: (value) => { status = value; }, holdReview: () => { holding = true; }, held: () => Boolean(release), release: () => release?.(), settled: () => settled,
      switchAdmin: async () => { await act(async () => { root.render(<CreatorReviewQueue key="second" actorId="other-admin" accessToken="unit-second" />); }); await waitFor("new admin queue", () => document.body.textContent?.includes("Second creator")); },
    });
  } finally {
    release?.();
    await act(async () => root.unmount());
    window.fetch = originalFetch;
  }
}

const tests: Array<[string, () => Promise<void>]> = [
  ["approval requires evidence and sends one versioned decision", () => withHarness(async ({ posts }) => {
    assert(button("Approve creator review").disabled, "Approval enabled without evidence");
    await check("Creator/content rights checked"); await enter("Internal review notes", "Reviewed content-rights evidence");
    assert(!button("Approve creator review").disabled, "Approval remained disabled");
    await act(async () => { const approve = button("Approve creator review"); approve.click(); approve.click(); });
    await waitFor("approval result", () => document.body.textContent?.includes("Creator review approved."));
    assert(posts.length === 1 && posts[0].expected_version === 2 && posts[0].decision === "approved", "Incorrect or duplicate decision");
  })],
  ["business identity and authority each need evidence notes", () => withHarness(async () => {
    await check("Creator/content rights checked"); await check("Business identity checked"); await check("Representative authority checked");
    await enter("Internal review notes", "Content evidence reviewed");
    assert(button("Approve creator review").disabled, "Business approval enabled without evidence notes");
    await enter("Business identity evidence notes", "Entity records checked");
    assert(button("Approve creator review").disabled, "Authority evidence was not required");
    await enter("Representative authority evidence notes", "Authority records checked");
    assert(!button("Approve creator review").disabled, "Evidence did not enable review");
  }, application("business"))],
  ["unclear KYC blocks approval while changes can be requested", () => withHarness(async ({ posts }) => {
    await check("Creator/content rights checked"); await enter("Internal review notes", "Evidence reviewed");
    assert(button("Approve creator review").disabled, "Unclear KYC allowed approval");
    await enter("Applicant feedback", "Please clarify the content rights"); await click("Request changes");
    await waitFor("change request", () => posts.length === 1);
    assert(posts[0].decision === "changes_requested", "Wrong review decision");
  }, { ...application(), kyc_clear: false })],
  ["stale review preserves notes until explicit reload", () => withHarness(async ({ responseStatus }) => {
    await enter("Applicant feedback", "Please add evidence"); await enter("Internal review notes", "Unsaved review notes");
    responseStatus(409); await click("Request changes");
    await waitFor("conflict", () => document.body.textContent?.includes("Your review notes are preserved"));
    assert(control("Internal review notes").value === "Unsaved review notes", "Conflict discarded review notes");
    await click("Reload application and discard review edits");
    await waitFor("reload", () => control("Internal review notes").value === "");
  })],
  ["revoked review access clears private detail", () => withHarness(async ({ responseStatus }) => {
    await enter("Applicant feedback", "Clarify rights"); responseStatus(403); await click("Request changes");
    await waitFor("revoked access", () => document.body.textContent?.includes("Review access is no longer available"));
    assert(!document.querySelector(".review-detail") && !document.querySelector(".application-list"), "Privileged data retained after denial");
  })],
  ["late review response cannot populate another admin session", () => withHarness(async ({ holdReview, held, release, settled, switchAdmin }) => {
    await enter("Applicant feedback", "Clarify rights"); holdReview(); await click("Request changes"); await waitFor("held review", held);
    await switchAdmin(); await act(async () => release()); await waitFor("old request settled", settled);
    assert(!document.querySelector(".review-detail") && !document.body.textContent?.includes("First creator"), "Previous admin response leaked");
  })],
  ["self review is disabled", () => withHarness(async () => {
    assert(button("Approve creator review").disabled && button("Request changes").disabled, "Self-review controls enabled");
    assert(document.body.textContent?.includes("You cannot review your own application"), "Self-review explanation missing");
  }, application(), "creator")],
];

const results: Array<{ name: string; passed: boolean; error?: string }> = [];
for (const [name, test] of tests) {
  try { await test(); results.push({ name, passed: true }); }
  catch (error) { results.push({ name, passed: false, error: error instanceof Error ? error.message : String(error) }); }
}
document.getElementById("results")!.textContent = JSON.stringify({ passed: results.filter((result) => result.passed).length, total: results.length, results }, null, 2);

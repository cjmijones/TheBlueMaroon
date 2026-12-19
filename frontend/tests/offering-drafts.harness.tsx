import { act, StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { AxiosError, AxiosHeaders, type AxiosAdapter, type InternalAxiosRequestConfig } from "axios";
import type { AuthChangeEvent, Session } from "@supabase/supabase-js";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { api } from "../src/lib/api";
import { supabase } from "../src/lib/supabase";
import OfferingDrafts from "../src/pages/OfferingDrafts";
import { ApiProvider } from "../src/providers/ApiProvider";
import { SupabaseAuthProvider } from "../src/providers/SupabaseAuthProvider";
import type { OfferingDraft } from "../src/hooks/useOfferingDrafts";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });
type Listener = (event: AuthChangeEvent, value: Session | null) => void;

function session(id: string): Session {
  return { access_token: `unit-${id}`, refresh_token: "unit-refresh", token_type: "bearer", expires_in: 3600, user: { id, app_metadata: {}, user_metadata: {}, aud: "authenticated", created_at: "2026-01-01" } };
}
function assert(condition: unknown, message: string): asserts condition {
  if (!condition) throw new Error(message);
}
function findButton(text: string) {
  return Array.from(document.querySelectorAll<HTMLButtonElement>("#root button")).find((item) => item.textContent?.trim() === text);
}
function findField(label: string) {
  return Array.from(document.querySelectorAll("#root label")).find((item) => item.textContent?.trim().startsWith(label))?.querySelector("input, textarea") as HTMLInputElement | HTMLTextAreaElement | null;
}
async function waitFor(label: string, predicate: () => unknown) {
  const end = Date.now() + 12000;
  while (Date.now() < end) {
    if (predicate()) return;
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
  }
  const screen = document.getElementById("root")?.textContent?.replace(/\s+/g, " ").slice(0, 700);
  throw new Error(`Timed out waiting for ${label}; screen: ${screen}`);
}
async function enter(label: string, value: string) {
  await waitFor(`field ${label}`, () => findField(label));
  const input = findField(label)!;
  const prototype = input instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(prototype, "value")?.set;
  assert(setter, "Input setter missing");
  await act(async () => { setter.call(input, value); input.dispatchEvent(new Event("input", { bubbles: true })); });
}
async function click(text: string) {
  await waitFor(`enabled button ${text}`, () => { const found = findButton(text); return found && !found.disabled; });
  await act(async () => { findButton(text)!.click(); });
}
function makeDraft(id: string, owner: string, title: string): OfferingDraft {
  return { id, creator_id: owner, status: "draft", version: 1, title, description: "", content_reference: null, revenue_share_bps: null, duration_months: null, funding_target: null, funding_maximum: null, proposed_payment_asset: null, funding_deadline: null, expense_policy: "", created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z" };
}

async function withHarness(check: (context: {
  drafts: OfferingDraft[];
  emit: (id: string) => Promise<void>;
  setConflict: () => void;
  delayRead: () => void;
  readDelayed: () => boolean;
  releaseRead: () => void;
  readSettled: () => boolean;
  delayPost: () => void;
  postDelayed: () => boolean;
  releasePost: () => void;
  postSettled: () => boolean;
  failDetails: () => void;
  delayDetail: () => void;
  detailDelayed: () => boolean;
  releaseDetail: () => void;
  posts: () => number;
  detailsRead: () => number;
  client: () => QueryClient;
}) => Promise<void>) {
  const oldAdapter = api.defaults.adapter;
  const oldRead = supabase.auth.getSession;
  const oldSubscribe = supabase.auth.onAuthStateChange;
  let current = session("a");
  let listener: Listener | undefined;
  let delayNextRead = false;
  let delayedRead: (() => void) | undefined;
  let finishedRead = false;
  let delayNextPost = false;
  let delayedPost: (() => void) | undefined;
  let finishedPost = false;
  let failDetailReads = false;
  let delayNextDetail = false;
  let delayedDetail: (() => void) | undefined;
  let nextId = 1;
  let postCount = 0;
  let conflict = false;
  let detailReads = 0;
  let client!: QueryClient;
  const drafts: OfferingDraft[] = [];
  const response = (config: InternalAxiosRequestConfig, data: unknown, status = 200) => ({ data, status, statusText: "OK", headers: new AxiosHeaders(), config });
  supabase.auth.getSession = async () => {
    if (delayNextRead) {
      delayNextRead = false;
      await new Promise<void>((resolve) => { delayedRead = resolve; });
      finishedRead = true;
    }
    return { data: { session: current }, error: null };
  };
  supabase.auth.onAuthStateChange = ((callback: Listener) => {
    listener = callback;
    return { data: { subscription: { id: "test", callback, unsubscribe: () => { if (listener === callback) listener = undefined; } } } };
  }) as typeof supabase.auth.onAuthStateChange;
  api.defaults.adapter = (async (config) => {
    const owner = String(config.headers.get("Authorization")).replace("Bearer unit-", "");
    const path = config.url ?? "";
    const method = config.method?.toLowerCase();
    if (method === "get" && path === "/offerings/publication-policy") return response(config, { active_policy: null });
    if (method === "get" && path === "/wallets/") return response(config, []);
    if (method === "get" && path === "/offerings/drafts") return response(config, { items: drafts.filter((item) => item.creator_id === owner).map((item) => ({ ...item })), total: drafts.filter((item) => item.creator_id === owner).length });
    if (method === "post" && path === "/offerings/drafts") {
      postCount++;
      const body = JSON.parse(String(config.data)) as { title: string };
      const item = makeDraft(String(nextId++), owner, body.title);
      drafts.push(item);
      if (delayNextPost) { delayNextPost = false; await new Promise<void>((resolve) => { delayedPost = resolve; }); finishedPost = true; }
      return response(config, { ...item }, 201);
    }
    const item = drafts.find((row) => path === `/offerings/drafts/${row.id}` && row.creator_id === owner);
    assert(item, `Missing mock draft for ${path}`);
    if (method === "get") {
      if (failDetailReads) throw new Error("Synthetic detail refresh failure");
      if (delayNextDetail) { delayNextDetail = false; await new Promise<void>((resolve) => { delayedDetail = resolve; }); }
      detailReads++;
      return response(config, { ...item });
    }
    if (method === "patch") {
      const body = JSON.parse(String(config.data)) as Record<string, unknown>;
      if (conflict || body.expected_version !== item.version) {
        conflict = false;
        throw new AxiosError("conflict", "ERR_BAD_REQUEST", config, {}, response(config, { detail: "stale" }, 409));
      }
      delete body.expected_version;
      Object.assign(item, body, { version: item.version + 1 });
      return response(config, { ...item });
    }
    throw new Error(`Unexpected request: ${method} ${path}`);
  }) as AxiosAdapter;
  const root = createRoot(document.getElementById("root")!);
  function CaptureClient() { client = useQueryClient(); return null; }
  try {
    await act(async () => { root.render(<StrictMode><MemoryRouter><SupabaseAuthProvider><ApiProvider><CaptureClient /><OfferingDrafts /></ApiProvider></SupabaseAuthProvider></MemoryRouter></StrictMode>); });
    await waitFor("empty draft list", () => document.getElementById("root")?.textContent?.includes("No drafts yet."));
    await check({
      drafts,
      emit: async (id) => { current = session(id); await act(async () => { listener?.("SIGNED_IN", current); }); },
      setConflict: () => { conflict = true; },
      delayRead: () => { delayNextRead = true; },
      readDelayed: () => Boolean(delayedRead),
      releaseRead: () => delayedRead?.(),
      readSettled: () => finishedRead,
      delayPost: () => { delayNextPost = true; },
      postDelayed: () => Boolean(delayedPost),
      releasePost: () => delayedPost?.(),
      postSettled: () => finishedPost,
      failDetails: () => { failDetailReads = true; },
      delayDetail: () => { delayNextDetail = true; },
      detailDelayed: () => Boolean(delayedDetail),
      releaseDetail: () => delayedDetail?.(),
      posts: () => postCount,
      detailsRead: () => detailReads,
      client: () => client,
    });
  } finally {
    delayedRead?.();
    delayedPost?.();
    delayedDetail?.();
    await act(async () => root.unmount());
    api.defaults.adapter = oldAdapter;
    supabase.auth.getSession = oldRead;
    supabase.auth.onAuthStateChange = oldSubscribe;
  }
}

async function createDraft(title: string) {
  await enter("New draft title", title);
  await click("Create draft");
  await waitFor("created draft editor", () => findField("Title")?.value === title);
}

async function runChecks() {
  const checks: Array<[string, Parameters<typeof withHarness>[0]]> = [
    ["create, save, and reopen a private draft", async ({ drafts, emit }) => {
      await createDraft("First video");
      await enter("Profit share offered", "12.34");
      await enter("Funding target", "123456789.123456789123456789");
      await click("Save draft");
      await waitFor("saved confirmation", () => document.getElementById("root")?.textContent?.includes("Draft saved."));
      assert(drafts[0].revenue_share_bps === 1234, "Percentage lost precision");
      assert(drafts[0].funding_target === "123456789.123456789123456789", "Money lost precision");
      await emit("b");
      await waitFor("second account empty list", () => document.getElementById("root")?.textContent?.includes("No drafts yet."));
      await emit("a");
      await click("First videoPrivate draft");
      await waitFor("reopened saved values", () => findField("Profit share offered")?.value === "12.34");
    }],
    ["stale save keeps edits until explicit reload", async ({ setConflict }) => {
      await createDraft("Conflict video");
      await enter("Description", "Keep my unsaved work");
      setConflict();
      await click("Save draft");
      await waitFor("conflict message", () => document.getElementById("root")?.textContent?.includes("Your edits are still here"));
      assert(findField("Description")?.value === "Keep my unsaved work", "Conflict replaced unsaved edits");
      await click("Reload latest and discard my edits");
      await waitFor("latest version", () => findField("Description")?.value === "");
    }],
    ["reopening waits for fresh data and preserves dirty edits", async ({ drafts, delayDetail, detailDelayed, releaseDetail, detailsRead, client, setConflict }) => {
      await createDraft("First video");
      await enter("Description", "Saved version two");
      await click("Save draft");
      await waitFor("saved version two", () => document.getElementById("root")?.textContent?.includes("Draft saved."));
      const cached = client().getQueryData<OfferingDraft>(["offering-draft", "a", drafts[0].id]);
      assert(cached?.version === 2 && cached.description === "Saved version two", "Save did not update the detail cache");
      await createDraft("Second video");
      delayDetail();
      await click("First videoPrivate draft");
      await waitFor("deferred opening refresh", detailDelayed);
      assert(!findField("Title"), "Cached editor opened before its fresh read finished");
      drafts[0].description = "Changed elsewhere";
      drafts[0].version = 3;
      await act(async () => { releaseDetail(); });
      await waitFor("latest version on reopen", () => findField("Description")?.value === "Changed elsewhere");
      assert(document.getElementById("root")?.textContent?.includes("version 3"), "Reopened editor did not use the latest version");
      await enter("Description", "Local unsaved edit");
      drafts[0].description = "Newer remote edit";
      drafts[0].version = 4;
      const before = detailsRead();
      setConflict();
      await click("Save draft");
      await waitFor("background refresh after conflict", () => detailsRead() > before);
      await waitFor("conflict message", () => document.getElementById("root")?.textContent?.includes("Your edits are still here"));
      assert(findField("Description")?.value === "Local unsaved edit", "Fresh background data overwrote dirty edits");
    }],
    ["failed background refresh preserves conflict edits", async ({ setConflict, failDetails }) => {
      await createDraft("Refresh video");
      await enter("Description", "Do not erase this");
      setConflict();
      failDetails();
      await click("Save draft");
      await waitFor("failed refresh notice", () => document.getElementById("root")?.textContent?.includes("Could not refresh the draft"));
      assert(findField("Description")?.value === "Do not erase this", "Failed refresh destroyed unsaved edits");
      assert(document.getElementById("root")?.textContent?.includes("Your edits are still here"), "Conflict state was lost after refresh failure");
    }],
    ["pending create freezes the current editor", async ({ delayPost, postDelayed, releasePost }) => {
      await createDraft("Original video");
      await enter("New draft title", "Next video");
      delayPost();
      await click("Create draft");
      await waitFor("delayed create", postDelayed);
      assert(findField("Description")?.matches(":disabled"), "Editor stayed editable during create");
      await act(async () => { releasePost(); });
      await waitFor("new editor", () => findField("Title")?.value === "Next video");
    }],
    ["pending reload freezes the current editor", async ({ setConflict, delayDetail, detailDelayed, releaseDetail }) => {
      await createDraft("Reload video");
      await enter("Description", "Unsaved work");
      setConflict();
      await click("Save draft");
      await waitFor("reload action", () => { const found = findButton("Reload latest and discard my edits"); return found && !found.disabled; });
      delayDetail();
      await click("Reload latest and discard my edits");
      await waitFor("delayed reload", detailDelayed);
      assert(findField("Description")?.matches(":disabled"), "Editor stayed editable during reload");
      assert(findField("Description")?.value === "Unsaved work", "Reload erased edits before a response");
      await act(async () => { releaseDetail(); });
      await waitFor("reloaded contents", () => findField("Description")?.value === "");
    }],
    ["account switch prevents a delayed authenticated post", async ({ emit, delayRead, readDelayed, releaseRead, readSettled, posts }) => {
      await enter("New draft title", "Must not be sent");
      delayRead();
      const before = posts();
      await click("Create draft");
      await waitFor("delayed auth read", readDelayed);
      await emit("b");
      await waitFor("new account workspace", () => findField("New draft title")?.value === "");
      await act(async () => { releaseRead(); });
      await waitFor("old session read to finish", readSettled);
      await act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)); });
      await waitFor("new account empty list", () => document.getElementById("root")?.textContent?.includes("No drafts yet."));
      assert(posts() === before, "A stale-account POST reached transport");
      assert(!document.getElementById("root")?.textContent?.includes("Must not be sent"), "Previous account draft leaked into new account");
    }],
    ["late mutation result cannot fill another account editor", async ({ emit, delayPost, postDelayed, releasePost, postSettled }) => {
      await enter("New draft title", "Late private draft");
      delayPost();
      await click("Create draft");
      await waitFor("delayed POST response", postDelayed);
      await emit("b");
      await waitFor("new account empty list", () => document.getElementById("root")?.textContent?.includes("No drafts yet."));
      await act(async () => { releasePost(); });
      await waitFor("old mutation response to finish", postSettled);
      await act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)); });
      await waitFor("new account workspace", () => findField("New draft title")?.value === "");
      assert(!document.getElementById("root")?.textContent?.includes("Late private draft"), "Late response leaked into new account");
      assert(!document.getElementById("root")?.textContent?.includes("Edit offering"), "Late response opened an editor under new account");
    }],
  ];
  const results: Array<{ name: string; passed: boolean; error?: string }> = [];
  for (const [name, check] of checks) {
    try { await withHarness(check); results.push({ name, passed: true }); }
    catch (error) { results.push({ name, passed: false, error: error instanceof Error ? error.message : String(error) }); }
    document.getElementById("results")!.textContent = JSON.stringify({ passed: results.filter((item) => item.passed).length, total: checks.length, results }, null, 2);
  }
}

void runChecks().catch((error) => { document.getElementById("results")!.textContent = String(error); });

import { act, StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { AxiosError, AxiosHeaders, type AxiosAdapter, type InternalAxiosRequestConfig } from "axios";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import type { AuthChangeEvent, Session } from "@supabase/supabase-js";
import { api } from "../src/lib/api";
import { supabase } from "../src/lib/supabase";
import CreatorApplication from "../src/pages/CreatorApplication";
import { ApiProvider } from "../src/providers/ApiProvider";
import { SupabaseAuthProvider } from "../src/providers/SupabaseAuthProvider";
import type { CreatorApplication as Application } from "../src/hooks/useCreatorApplication";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });
type Listener = (event: AuthChangeEvent, value: Session | null) => void;
function session(id: string): Session {
  return { access_token: `unit-${id}`, refresh_token: "unit-refresh", token_type: "bearer", expires_in: 3600, user: { id, app_metadata: {}, user_metadata: {}, aud: "authenticated", created_at: "2026-01-01" } };
}
function assert(condition: unknown, message: string): asserts condition { if (!condition) throw new Error(message); }
function button(text: string) { return Array.from(document.querySelectorAll<HTMLButtonElement>("#root button")).find((item) => item.textContent?.trim() === text); }
function field(label: string) { return Array.from(document.querySelectorAll("#root label")).find((item) => item.textContent?.trim().startsWith(label))?.querySelector("input, textarea, select") as HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement | null; }
async function waitFor(label: string, predicate: () => unknown) {
  const end = Date.now() + 12000;
  while (Date.now() < end) {
    if (predicate()) return;
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); });
  }
  throw new Error(`Timed out waiting for ${label}; screen: ${document.getElementById("root")?.textContent?.replace(/\s+/g, " ").slice(0, 700)}`);
}
async function enter(label: string, value: string) {
  await waitFor(`field ${label}`, () => field(label));
  const target = field(label)!;
  const prototype = target instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : target instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(prototype, "value")?.set;
  assert(setter, "Missing input setter");
  await act(async () => { setter.call(target, value); target.dispatchEvent(new Event(target instanceof HTMLSelectElement ? "change" : "input", { bubbles: true })); });
}
async function click(text: string) {
  await waitFor(`enabled button ${text}`, () => { const target = button(text); return target && !target.disabled; });
  await act(async () => { button(text)!.click(); });
}
function makeApplication(owner: string, body: { applicant_type: "individual" | "business"; display_name: string }): Application {
  return { id: `app-${owner}`, applicant_id: owner, applicant_type: body.applicant_type, display_name: body.display_name, business_name: null, representative_role: null, creator_summary: "", audience_summary: "", sample_content_title: "", sample_content_summary: "", rights_statement: "", content_reference: null, status: "draft", version: 1, submitted_at: null, reviewed_at: null, feedback: "", created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z" };
}

async function withHarness(check: (context: {
  apps: Map<string, Application>;
  emit: (id: string) => Promise<void>;
  client: () => QueryClient;
  delayRead: () => void;
  readDelayed: () => boolean;
  releaseRead: () => void;
  readSettled: () => boolean;
  delayPost: () => void;
  postDelayed: () => boolean;
  releasePost: () => void;
  postSettled: () => boolean;
  creates: () => number;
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
  let creates = 0;
  let client!: QueryClient;
  const apps = new Map<string, Application>();
  const response = (config: InternalAxiosRequestConfig, data: unknown, status = 200) => ({ data, status, statusText: "OK", headers: new AxiosHeaders(), config });
  supabase.auth.getSession = async () => {
    if (delayNextRead) { delayNextRead = false; await new Promise<void>((resolve) => { delayedRead = resolve; }); finishedRead = true; }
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
    if (path === "/creator-application" && method === "get") return response(config, { application: apps.has(owner) ? { ...apps.get(owner)! } : null });
    if (path === "/creator-application" && method === "post") {
      creates++;
      const body = JSON.parse(String(config.data)) as { applicant_type: "individual" | "business"; display_name: string };
      if (apps.has(owner)) throw new AxiosError("conflict", "ERR_BAD_REQUEST", config, {}, response(config, { detail: "exists" }, 409));
      const app = makeApplication(owner, body);
      apps.set(owner, app);
      if (delayNextPost) { delayNextPost = false; await new Promise<void>((resolve) => { delayedPost = resolve; }); finishedPost = true; }
      return response(config, { ...app }, 201);
    }
    const app = apps.get(owner);
    assert(app, `No mock application for ${owner}`);
    const body = JSON.parse(String(config.data)) as Record<string, unknown>;
    if (body.expected_version !== app.version || !["draft", "changes_requested"].includes(app.status)) throw new AxiosError("conflict", "ERR_BAD_REQUEST", config, {}, response(config, { detail: "stale" }, 409));
    if (path === "/creator-application" && method === "patch") {
      delete body.expected_version;
      Object.assign(app, body, { version: app.version + 1 });
      return response(config, { ...app });
    }
    if (path === "/creator-application/submit" && method === "post") {
      app.status = "submitted"; app.version++; app.submitted_at = "2026-01-02T00:00:00Z";
      return response(config, { ...app });
    }
    throw new Error(`Unexpected request: ${method} ${path}`);
  }) as AxiosAdapter;
  const root = createRoot(document.getElementById("root")!);
  function CaptureClient() { client = useQueryClient(); return null; }
  try {
    await act(async () => { root.render(<StrictMode><SupabaseAuthProvider><ApiProvider><CaptureClient /><CreatorApplication /></ApiProvider></SupabaseAuthProvider></StrictMode>); });
    await waitFor("new application form", () => button("Create application"));
    await check({ apps, client: () => client, emit: async (id) => { current = session(id); await act(async () => { listener?.("SIGNED_IN", current); }); }, delayRead: () => { delayNextRead = true; }, readDelayed: () => Boolean(delayedRead), releaseRead: () => delayedRead?.(), readSettled: () => finishedRead, delayPost: () => { delayNextPost = true; }, postDelayed: () => Boolean(delayedPost), releasePost: () => delayedPost?.(), postSettled: () => finishedPost, creates: () => creates });
  } finally {
    delayedRead?.(); delayedPost?.();
    await act(async () => root.unmount());
    api.defaults.adapter = oldAdapter;
    supabase.auth.getSession = oldRead;
    supabase.auth.onAuthStateChange = oldSubscribe;
  }
}

async function create(type = "individual", name = "Creator A") {
  await enter("Applicant type", type); await enter("Display name", name); await click("Create application");
  await waitFor("created application editor", () => document.getElementById("root")?.textContent?.includes("Your creator application"));
}
async function complete() {
  await enter("Creator description", "I create videos."); await enter("Audience description", "An established audience."); await enter("Sample content title", "Planned episode"); await enter("Sample content description", "A planned video."); await enter("Rights statement", "I hold the relevant rights.");
  await click("Save application");
  await waitFor("save confirmation", () => document.getElementById("root")?.textContent?.includes("Application saved."));
}
async function submit() {
  await click("Submit for review");
  await waitFor("submitted status", () => document.getElementById("root")?.textContent?.includes("Submitted for review - version"));
}
async function refresh(client: QueryClient) { await act(async () => { await client.invalidateQueries({ queryKey: ["creator-application", "a"] }); }); }

async function runChecks() {
  const checks: Array<[string, Parameters<typeof withHarness>[0]]> = [
    ["draft persists across account switch and reopen", async ({ apps, emit }) => {
      await create("business", "Studio A"); await enter("Business name", "Studio A LLC"); await enter("Representative role", "Manager"); await enter("Creator description", "A production studio."); await click("Save application");
      await waitFor("save confirmation", () => document.getElementById("root")?.textContent?.includes("Application saved."));
      assert(apps.get("a")?.business_name === "Studio A LLC", "Business name was not saved");
      await emit("b"); await waitFor("other account form", () => button("Create application")); await emit("a");
      await waitFor("saved application reopened", () => field("Creator description")?.value === "A production studio.");
      assert(field("Representative role")?.value === "Manager", "Representative role was not restored");
    }],
    ["incomplete application is not submitted", async ({ apps }) => {
      await create(); await click("Submit for review");
      await waitFor("missing field message", () => document.getElementById("root")?.textContent?.includes("Complete these fields before submitting"));
      assert(apps.get("a")?.status === "draft", "Incomplete application was submitted");
    }],
    ["business authority fields are required and unsaved edits cannot submit", async ({ apps }) => {
      await create("business", "Studio A");
      await enter("Creator description", "Unsaved creator details");
      assert(button("Submit for review")?.disabled, "Unsaved changes did not disable submit");
      await complete();
      await click("Submit for review");
      await waitFor("business requirements", () => document.getElementById("root")?.textContent?.includes("Business name, Representative role"));
      assert(apps.get("a")?.status === "draft", "Business application was submitted without authority details");
    }],
    ["submitted application becomes locked", async ({ apps }) => {
      await create(); await complete(); await submit();
      assert(apps.get("a")?.status === "submitted", "Application was not submitted");
      assert(field("Creator description")?.matches(":disabled"), "Submitted form is still editable");
      assert(!button("Save application"), "Submitted form still has a save button");
    }],
    ["requested changes can be saved and resubmitted", async ({ apps, client }) => {
      await create(); await complete(); await submit();
      const app = apps.get("a")!; app.status = "changes_requested"; app.feedback = "Please describe the audience further."; app.version++;
      await refresh(client());
      await waitFor("review feedback", () => document.getElementById("root")?.textContent?.includes("Please describe the audience further."));
      await enter("Audience description", "A larger detailed audience."); await click("Save application");
      await waitFor("save confirmation", () => document.getElementById("root")?.textContent?.includes("Application saved."));
      await click("Resubmit for review"); await waitFor("resubmitted status", () => document.getElementById("root")?.textContent?.includes("Submitted for review - version"));
      assert(apps.get("a")?.status === "submitted", "Application did not return to submitted status");
    }],
    ["dirty refresh and stale save preserve edits", async ({ apps, client }) => {
      await create(); await enter("Creator description", "My unsaved edit");
      const app = apps.get("a")!; app.creator_summary = "Remote update"; app.version++;
      await refresh(client());
      await waitFor("newer version notice", () => document.getElementById("root")?.textContent?.includes("A newer version is available."));
      assert(field("Creator description")?.value === "My unsaved edit", "Refresh erased unsaved edits");
      await click("Save application"); await waitFor("conflict message", () => document.getElementById("root")?.textContent?.includes("Your edits are still here"));
      assert(field("Creator description")?.value === "My unsaved edit", "Conflict erased unsaved edits");
      await click("Reload latest and discard my edits"); await waitFor("latest application", () => field("Creator description")?.value === "Remote update");
    }],
    ["account switch blocks a delayed old-account post", async ({ emit, delayRead, readDelayed, releaseRead, readSettled, creates }) => {
      await enter("Applicant type", "individual"); await enter("Display name", "Old private name"); delayRead(); const before = creates(); await click("Create application");
      await waitFor("delayed auth read", readDelayed); await emit("b"); await waitFor("new account form", () => field("Display name")?.value === "");
      await act(async () => { releaseRead(); }); await waitFor("old read to settle", readSettled); await act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)); });
      assert(creates() === before, "Old account POST reached transport");
      assert(!document.getElementById("root")?.textContent?.includes("Old private name"), "Old account data leaked");
    }],
    ["late create result does not fill another account", async ({ emit, delayPost, postDelayed, releasePost, postSettled }) => {
      await enter("Applicant type", "individual"); await enter("Display name", "Delayed private name"); delayPost(); await click("Create application");
      await waitFor("delayed response", postDelayed); await emit("b"); await waitFor("new account form", () => field("Display name")?.value === "");
      await act(async () => { releasePost(); }); await waitFor("old response to settle", postSettled); await act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)); });
      assert(!document.getElementById("root")?.textContent?.includes("Your creator application"), "Old response opened another account's application");
      assert(field("Display name")?.value === "", "Old response filled another account's form");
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

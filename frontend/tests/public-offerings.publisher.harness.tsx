import { act, StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { AxiosError, AxiosHeaders, type AxiosAdapter, type InternalAxiosRequestConfig } from "axios";
import type { AuthChangeEvent, Session } from "@supabase/supabase-js";
import { api } from "../src/lib/api";
import { supabase } from "../src/lib/supabase";
import OfferingDrafts from "../src/pages/OfferingDrafts";
import { ApiProvider } from "../src/providers/ApiProvider";
import { SupabaseAuthProvider } from "../src/providers/SupabaseAuthProvider";
import type { OfferingDraft } from "../src/hooks/useOfferingDrafts";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });
type Listener = (event: AuthChangeEvent, value: Session | null) => void;
function session(id: string): Session { return { access_token: `unit-${id}`, refresh_token: "unit-refresh", token_type: "bearer", expires_in: 3600, user: { id, app_metadata: {}, user_metadata: {}, aud: "authenticated", created_at: "2026-01-01" } }; }
function assert(value: unknown, message: string): asserts value { if (!value) throw new Error(message); }
function button(text: string) { return Array.from(document.querySelectorAll<HTMLButtonElement>("#root button")).find((item) => item.textContent?.trim() === text); }
function field(label: string) { return Array.from(document.querySelectorAll("#root label")).find((item) => item.textContent?.trim().startsWith(label))?.querySelector("input, textarea, select") as HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement | null; }
async function waitFor(label: string, predicate: () => unknown) {
  const end = Date.now() + 12000;
  while (Date.now() < end) { if (predicate()) return; await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); }); }
  throw new Error(`Timed out waiting for ${label}; screen: ${document.getElementById("root")?.textContent?.replace(/\s+/g, " ").slice(0, 900)}`);
}
async function enter(label: string, value: string) {
  await waitFor(`field ${label}`, () => field(label));
  const target = field(label)!;
  const prototype = target instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : target instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(prototype, "value")?.set;
  assert(setter, "Missing input setter");
  await act(async () => { setter.call(target, value); target.dispatchEvent(new Event(target instanceof HTMLSelectElement ? "change" : "input", { bubbles: true })); });
}
async function click(text: string) { await waitFor(`enabled button ${text}`, () => { const item = button(text); return item && !item.disabled; }); await act(async () => { button(text)!.click(); }); }
function makeDraft(id: string, title: string): OfferingDraft {
  return { id, creator_id: "a", status: "draft", version: 1, title, description: "A planned video", content_reference: "https://example.com/video", revenue_share_bps: 1000, duration_months: 12, funding_target: "1000", funding_maximum: "2000", proposed_payment_asset: "USDC", funding_deadline: "2027-01-01T00:00:00Z", expense_policy: "Editing capped at 100", created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z" };
}
async function withHarness(check: (ctx: { drafts: OfferingDraft[]; emit: (id: string) => Promise<void>; conflict: () => void; delayRead: () => void; readDelayed: () => boolean; releaseRead: () => void; readSettled: () => boolean; publishes: () => number; }) => Promise<void>) {
  const oldAdapter = api.defaults.adapter;
  const oldRead = supabase.auth.getSession;
  const oldSubscribe = supabase.auth.onAuthStateChange;
  let current = session("a"); let listener: Listener | undefined;
  let conflict = false; let delayNextRead = false; let delayedRead: (() => void) | undefined; let finishedRead = false; let publishes = 0;
  const drafts = [makeDraft("1", "First episode"), makeDraft("2", "Second episode")];
  const response = (config: InternalAxiosRequestConfig, data: unknown, status = 200) => ({ data, status, statusText: "OK", headers: new AxiosHeaders(), config });
  supabase.auth.getSession = async () => { if (delayNextRead) { delayNextRead = false; await new Promise<void>((resolve) => { delayedRead = resolve; }); finishedRead = true; } return { data: { session: current }, error: null }; };
  supabase.auth.onAuthStateChange = ((callback: Listener) => { listener = callback; return { data: { subscription: { id: "test", callback, unsubscribe: () => { if (listener === callback) listener = undefined; } } } }; }) as typeof supabase.auth.onAuthStateChange;
  api.defaults.adapter = (async (config) => {
    const owner = String(config.headers.get("Authorization")).replace("Bearer unit-", "");
    const path = config.url ?? ""; const method = config.method?.toLowerCase();
    if (path === "/offerings/drafts" && method === "get") return response(config, { items: drafts.filter((item) => item.creator_id === owner).map((item) => ({ ...item })), total: drafts.filter((item) => item.creator_id === owner).length });
    if (path === "/offerings/publication-policy" && method === "get") return response(config, { active_policy: { id: "policy", version: "pilot-1", rules: { min_share_bps: 100, max_share_bps: 5000, min_duration_months: 1, max_duration_months: 60, min_funding_target: "100", max_funding_maximum: "100000", min_deadline_hours: 24, max_deadline_hours: 10000, allowed_payment_labels: ["USDC"], amount_basis: "proposed_asset_units" } } });
    if (path === "/wallets/" && method === "get") return response(config, owner === "a" ? [{ address: "0x1111111111111111111111111111111111111111", chain_id: 1, ens_name: null, is_primary: true, linked_at: "2026-01-01T00:00:00Z" }] : []);
    const item = drafts.find((row) => (path === `/offerings/drafts/${row.id}` || path === `/offerings/drafts/${row.id}/publish`) && row.creator_id === owner);
    assert(item, `No mock draft for ${path}`);
    if (method === "get") return response(config, { ...item });
    if (method === "post" && path.endsWith("/publish")) {
      publishes++;
      const body = JSON.parse(String(config.data)) as { expected_version: number; wallet_address: string; public_creator_name: string };
      if (conflict || body.expected_version !== item.version) { conflict = false; throw new AxiosError("conflict", "ERR_BAD_REQUEST", config, {}, response(config, { detail: "Policy changed; review it again." }, 409)); }
      assert(body.wallet_address === "0x1111111111111111111111111111111111111111" && body.public_creator_name === "Public Studio", "Incorrect publication request");
      item.status = "published"; item.version++;
      return response(config, { id: item.id, title: item.title, public_creator_name: body.public_creator_name, creator_type: "individual", revenue_share_bps: item.revenue_share_bps, duration_months: item.duration_months, funding_target: item.funding_target, funding_maximum: item.funding_maximum, proposed_payment_asset: item.proposed_payment_asset, published_at: "2026-01-01T00:00:00Z", funding_status: "not_open", description: item.description, content_reference: item.content_reference, funding_deadline: item.funding_deadline, expense_policy: item.expense_policy, policy_version: "pilot-1", terms_hash: "abcdef" }, 201);
    }
    throw new Error(`Unexpected request: ${method} ${path}`);
  }) as AxiosAdapter;
  const root = createRoot(document.getElementById("root")!);
  try {
    await act(async () => { root.render(<StrictMode><MemoryRouter><SupabaseAuthProvider><ApiProvider><OfferingDrafts /></ApiProvider></SupabaseAuthProvider></MemoryRouter></StrictMode>); });
    await click("First episodePrivate draft");
    await waitFor("publication wallet", () => field("Linked wallet") && document.getElementById("root")?.textContent?.includes("0x1111111111111111111111111111111111111111"));
    await enter("Public creator name", "Public Studio"); await enter("Linked wallet", "0x1111111111111111111111111111111111111111");
    await check({ drafts, emit: async (id) => { current = session(id); await act(async () => { listener?.("SIGNED_IN", current); }); }, conflict: () => { conflict = true; }, delayRead: () => { delayNextRead = true; }, readDelayed: () => Boolean(delayedRead), releaseRead: () => delayedRead?.(), readSettled: () => finishedRead, publishes: () => publishes });
  } finally { delayedRead?.(); await act(async () => root.unmount()); api.defaults.adapter = oldAdapter; supabase.auth.getSession = oldRead; supabase.auth.onAuthStateChange = oldSubscribe; }
}
async function runChecks() {
  const checks: Array<[string, Parameters<typeof withHarness>[0]]> = [
    ["publication previews public fields and creates read-only offering", async ({ drafts }) => {
      const screen = document.getElementById("root")!.textContent!;
      assert(screen.includes("Public Studio") && screen.includes("A planned video") && screen.includes("Editing capped at 100") && screen.includes("https://example.com/video"), "Public preview omitted a disclosure");
      await click("Publish offering");
      await waitFor("published state", () => document.getElementById("root")?.textContent?.includes("Published offering"));
      assert(drafts[0].status === "published" && field("Title")?.matches(":disabled"), "Published terms stayed editable");
      assert(!button("Save draft") && document.getElementById("root")?.textContent?.includes("Funding is not open."), "Published editor exposed save or omitted funding state");
      await click("Second episodePrivate draft"); await click("First episodePublished");
      await waitFor("published offering reopened", () => document.getElementById("root")?.textContent?.includes("Published offering"));
      assert(field("Title")?.matches(":disabled") && !button("Publish offering"), "Reopened published offering became editable");
    }],
    ["policy conflict keeps publication inputs", async ({ conflict }) => {
      conflict(); await click("Publish offering");
      await waitFor("conflict", () => document.getElementById("root")?.textContent?.includes("Policy changed; review it again."));
      assert(field("Public creator name")?.value === "Public Studio", "Conflict erased public name");
      assert(field("Linked wallet")?.value === "0x1111111111111111111111111111111111111111", "Conflict erased selected wallet");
      assert(button("Reload latest draft"), "Conflict omitted a draft reload option");
    }],
    ["account switch blocks delayed publication", async ({ emit, delayRead, readDelayed, releaseRead, readSettled, publishes }) => {
      delayRead(); const before = publishes(); await click("Publish offering");
      await waitFor("delayed auth", readDelayed); await emit("b");
      await waitFor("other account", () => document.getElementById("root")?.textContent?.includes("No drafts yet."));
      await act(async () => { releaseRead(); }); await waitFor("old auth settled", readSettled); await act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)); });
      assert(publishes() === before, "Old account publication reached transport");
      assert(!document.getElementById("root")?.textContent?.includes("First episode"), "Old account draft leaked");
    }],
  ];
  const results: Array<{ name: string; passed: boolean; error?: string }> = [];
  for (const [name, check] of checks) {
    try { await withHarness(check); results.push({ name, passed: true }); } catch (error) { results.push({ name, passed: false, error: error instanceof Error ? error.message : String(error) }); }
    document.getElementById("results")!.textContent = JSON.stringify({ passed: results.filter((item) => item.passed).length, total: checks.length, results }, null, 2);
  }
}
void runChecks().catch((error) => { document.getElementById("results")!.textContent = String(error); });

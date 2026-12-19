import { act, StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import type { AuthChangeEvent, Session } from "@supabase/supabase-js";
import { AppWrapper } from "../src/components/common/PageMeta";
import { PublicCatalog, PublicOfferingPage } from "../src/pages/PublicOfferings";
import { publicOfferingClient } from "../src/hooks/usePublicOfferings";
import { supabase } from "../src/lib/supabase";
import { SupabaseAuthProvider, useSupabaseAuth } from "../src/providers/SupabaseAuthProvider";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });
type Listener = (event: AuthChangeEvent, value: Session | null) => void;
function assert(value: unknown, message: string): asserts value { if (!value) throw new Error(message); }
async function waitFor(label: string, predicate: () => unknown) {
  const end = Date.now() + 12000;
  while (Date.now() < end) { if (predicate()) return; await act(async () => { await new Promise((resolve) => setTimeout(resolve, 25)); }); }
  throw new Error(`Timed out waiting for ${label}; screen: ${document.getElementById("root")?.textContent?.replace(/\s+/g, " ").slice(0, 700)}`);
}

async function withPage(path: string, check: (requests: Array<{ url: string; headers: Headers; credentials?: RequestCredentials; cache?: RequestCache }>, context: { remountRevoked: (mode: "not-found" | "empty") => Promise<void>; held: () => boolean; release: () => void }) => Promise<void>, loggedIn = false) {
  const previousFetch = window.fetch;
  const previousRead = supabase.auth.getSession;
  const previousSubscribe = supabase.auth.onAuthStateChange;
  const requests: Array<{ url: string; headers: Headers; credentials?: RequestCredentials; cache?: RequestCache }> = [];
  let revoked: "not-found" | "empty" | null = null;
  let release: (() => void) | undefined;
  supabase.auth.getSession = loggedIn ? async () => ({ data: { session: { access_token: "private-token", refresh_token: "refresh", token_type: "bearer", expires_in: 3600, user: { id: "signed-in", app_metadata: {}, user_metadata: {}, aud: "authenticated", created_at: "2026-01-01" } } }, error: null }) : () => new Promise(() => {});
  supabase.auth.onAuthStateChange = ((callback: Listener) => ({ data: { subscription: { id: "test", callback, unsubscribe: () => {} } } })) as typeof supabase.auth.onAuthStateChange;
  const summary = { id: "public-1", title: "Planned episode", summary: "A creator's next video.", public_creator_name: "Public Studio", creator_type: "business", revenue_share_bps: 1234, duration_months: 24, funding_target: "1000.000000000000000001", funding_maximum: "2000", proposed_payment_asset: "USDC", published_at: "2026-01-01T00:00:00Z", funding_status: "not_open", private_identity: "PRIVATE-DO-NOT-SHOW" };
  const { summary: summaryText, ...detailFields } = summary;
  void summaryText;
  const detail = { ...detailFields, description: "A detailed planned episode.", content_reference: "https://example.com/content", funding_deadline: "2027-01-01T00:00:00Z", expense_policy: "Editing capped at 100", policy_version: "pilot-7", terms_hash: "abcdef1234" };
  window.fetch = async (request, options) => {
    const url = String(request);
    requests.push({ url, headers: new Headers(options?.headers), credentials: options?.credentials, cache: options?.cache });
    if (revoked) {
      const mode = revoked;
      return new Promise<Response>((resolve) => { release = () => resolve(mode === "not-found" ? new Response("{}", { status: 404 }) : new Response(JSON.stringify({ items: [], total: 0 }), { status: 200, headers: { "Content-Type": "application/json" } })); });
    }
    if (url.includes("/public/offerings/private")) return new Response("{}", { status: 404 });
    if (url.includes("/public/offerings/public-1/auction")) return new Response(JSON.stringify({ offering_id: "public-1", status: "not_open", active_bid_count: 0, total_active_quantity: 0 }), { status: 200, headers: { "Content-Type": "application/json" } });
    if (url.includes("/public/offerings/public-1")) return new Response(JSON.stringify(detail), { status: 200, headers: { "Content-Type": "application/json" } });
    if (url.includes("/public/offerings?")) return new Response(JSON.stringify({ items: [summary], total: 1 }), { status: 200, headers: { "Content-Type": "application/json" } });
    throw new Error(`Unexpected public request: ${url}`);
  };
  publicOfferingClient.clear();
  const root = createRoot(document.getElementById("root")!);
  function AuthGate({ children }: { children: React.ReactNode }) { const auth = useSupabaseAuth(); return !loggedIn || auth.isAuthenticated ? children : null; }
  const element = () => <StrictMode><MemoryRouter initialEntries={[path]}><SupabaseAuthProvider><AppWrapper><AuthGate><Routes><Route path="/explore" element={<PublicCatalog />} /><Route path="/offerings/:id" element={<PublicOfferingPage />} /></Routes></AuthGate></AppWrapper></SupabaseAuthProvider></MemoryRouter></StrictMode>;
  try {
    await act(async () => { root.render(element()); });
    await check(requests, { remountRevoked: async (mode) => { await act(async () => root.render(null)); revoked = mode; await act(async () => root.render(element())); }, held: () => Boolean(release), release: () => release?.() });
  } finally {
    release?.();
    await act(async () => root.unmount());
    publicOfferingClient.clear();
    window.fetch = previousFetch;
    supabase.auth.getSession = previousRead;
    supabase.auth.onAuthStateChange = previousSubscribe;
  }
}

async function runChecks() {
  const checks: Array<[string, string, Parameters<typeof withPage>[1], boolean?]> = [
    ["catalog loads anonymously while auth remains unresolved", "/explore", async (requests) => {
      await waitFor("catalog item", () => document.getElementById("root")?.textContent?.includes("Planned episode"));
      const screen = document.getElementById("root")!.textContent!;
      assert(screen.includes("funding not open") && screen.includes("12.34%") && screen.includes("1000.000000000000000001") && screen.includes("business creator") && screen.includes("Published:"), "Catalog omitted proposed terms, creator type, publication time, or closed funding");
      assert(!screen.includes("PRIVATE-DO-NOT-SHOW"), "Catalog rendered a private field");
      assert(requests.length > 0 && requests.every((request) => !request.headers.has("Authorization") && request.credentials === "omit" && request.cache === "no-store"), "Public request carried credentials or allowed browser caching");
    }],
    ["public detail shows disclosed terms without purchase", "/offerings/public-1", async (requests) => {
      await waitFor("detail", () => document.getElementById("root")?.textContent?.includes("A detailed planned episode."));
      const screen = document.getElementById("root")!.textContent!;
      assert(screen.includes("Editing capped at 100") && screen.includes("Funding is not open.") && screen.includes("Policy version pilot-7"), "Detail omitted disclosure or funding state");
      assert(!screen.includes("PRIVATE-DO-NOT-SHOW") && !Array.from(document.querySelectorAll("button")).some((item) => /buy|purchase/i.test(item.textContent ?? "")), "Detail exposed private data or a purchase action");
      assert(requests.every((request) => !request.headers.has("Authorization") && request.credentials === "omit" && request.cache === "no-store"), "Detail request carried credentials or allowed browser caching");
    }],
    ["nonpublic draft returns public 404", "/offerings/private", async () => {
      await waitFor("not found", () => document.getElementById("root")?.textContent?.includes("Offering not found"));
      assert(!document.getElementById("root")?.textContent?.includes("PRIVATE-DO-NOT-SHOW"), "Private information rendered on 404");
    }],
    ["public fetch remains anonymous after sign-in", "/explore", async (requests) => {
      await waitFor("signed-in catalog", () => document.getElementById("root")?.textContent?.includes("My offerings"));
      await waitFor("public request", () => requests.length > 0);
      assert(requests.every((request) => !request.headers.has("Authorization") && request.credentials === "omit" && request.cache === "no-store"), "Signed-in public request sent credentials or allowed browser caching");
    }, true],
    ["revoked detail stays hidden during fresh 404", "/offerings/public-1", async (_requests, context) => {
      await waitFor("initial detail", () => document.getElementById("root")?.textContent?.includes("A detailed planned episode."));
      await context.remountRevoked("not-found");
      await waitFor("pending detail read", context.held);
      assert(!document.getElementById("root")?.textContent?.includes("A detailed planned episode."), "Cached revoked detail appeared before verification");
      await act(async () => { context.release(); });
      await waitFor("revoked detail 404", () => document.getElementById("root")?.textContent?.includes("Offering not found"));
      assert(!document.getElementById("root")?.textContent?.includes("A detailed planned episode."), "Revoked detail remained after 404");
    }],
    ["revoked catalog item stays hidden during fresh empty read", "/explore", async (_requests, context) => {
      await waitFor("initial catalog", () => document.getElementById("root")?.textContent?.includes("Planned episode"));
      await context.remountRevoked("empty");
      await waitFor("pending catalog read", context.held);
      assert(!document.getElementById("root")?.textContent?.includes("Planned episode"), "Cached revoked listing appeared before verification");
      await act(async () => { context.release(); });
      await waitFor("empty catalog", () => document.getElementById("root")?.textContent?.includes("No offerings found"));
      assert(!document.getElementById("root")?.textContent?.includes("Planned episode"), "Revoked listing remained after empty response");
    }],
  ];
  const results: Array<{ name: string; passed: boolean; error?: string }> = [];
  for (const [name, path, check, loggedIn] of checks) {
    try { await withPage(path, check, loggedIn); results.push({ name, passed: true }); } catch (error) { results.push({ name, passed: false, error: error instanceof Error ? error.message : String(error) }); }
    document.getElementById("results")!.textContent = JSON.stringify({ passed: results.filter((item) => item.passed).length, total: checks.length, results }, null, 2);
  }
}
void runChecks().catch((error) => { document.getElementById("results")!.textContent = String(error); });

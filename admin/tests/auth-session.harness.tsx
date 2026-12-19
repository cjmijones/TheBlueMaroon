import { act } from "react";
import { createRoot } from "react-dom/client";
import type { AuthChangeEvent, Session } from "@supabase/supabase-js";

import App from "../src/App";
import { supabase } from "../src/lib/supabase";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

type Listener = (event: AuthChangeEvent, value: Session | null) => void;
const session = {
  access_token: "unit-admin-token", refresh_token: "unit-refresh", token_type: "bearer", expires_in: 3600,
  user: { id: "unit-admin", email: "admin@example.test", app_metadata: {}, user_metadata: {}, aud: "authenticated", created_at: "2026-01-01" },
} as Session;
const admin = {
  user_id: "unit-admin", email: "admin@example.test", name: "Test admin", picture: null, roles: ["admin"],
  verification: { kyc_status: "pending", id_verified_at: null, aml_status: "pending", aml_score: null, aml_checked_at: null, didit_session_id: null },
  wallets: { linked_count: 0, has_linked_wallet: false, items: [] },
  capabilities: { can_transact: false, can_create_asset: false, can_fractionalize: false }, created_at: null, last_login: null,
};
let listener: Listener | undefined;
let release!: () => void;
const pending = new Promise<void>((resolve) => { release = resolve; });
const initial = new Promise<Awaited<ReturnType<typeof supabase.auth.getSession>>>(() => {});
supabase.auth.getSession = () => initial;
supabase.auth.onAuthStateChange = ((callback: Listener) => {
  listener = callback;
  return { data: { subscription: { id: "unit", callback, unsubscribe: () => { listener = undefined; } } } };
}) as typeof supabase.auth.onAuthStateChange;
const originalFetch = window.fetch;
let adminRequests = 0;
window.fetch = async (input) => {
  const url = String(input);
  if (url.endsWith("/api/admin/me")) {
    adminRequests += 1;
    await pending;
    return Response.json({ admin });
  }
  if (url.includes("/api/admin/users")) return Response.json({ users: [], limit: 26, offset: 0 });
  if (url.includes("/api/admin/creator-applications")) return Response.json({ items: [], total: 0 });
  if (url.includes("/api/admin/offering-policy")) return Response.json({ active_policy: null });
  throw new Error("Unexpected test request");
};
const root = createRoot(document.getElementById("root")!);
const results: Array<{ name: string; passed: boolean; error?: string }> = [];
try {
  await act(async () => root.render(<App />));
  await act(async () => { listener?.("SIGNED_IN", session); });
  await act(async () => { listener?.("SIGNED_IN", session); });
  await act(async () => { release(); await new Promise((resolve) => setTimeout(resolve, 20)); });
  const rendered = document.getElementById("root")!.textContent ?? "";
  if (adminRequests !== 1 || rendered.includes("Checking admin access") || !rendered.includes("admin@example.test")) {
    throw new Error("Repeated same-token auth event invalidated admin access without reloading");
  }
  results.push({ name: "same-token event preserves in-flight admin lookup", passed: true });
  await act(async () => { listener?.("SIGNED_OUT", null); });
  if (document.getElementById("root")!.textContent?.includes("admin@example.test")) throw new Error("Logout retained privileged data");
  results.push({ name: "admin logout removes privileged data", passed: true });
} catch (error) {
  results.push({ name: "admin auth lifecycle", passed: false, error: error instanceof Error ? error.message : String(error) });
} finally {
  await act(async () => root.unmount());
  window.fetch = originalFetch;
}
document.getElementById("results")!.textContent = JSON.stringify({
  passed: results.filter((result) => result.passed).length, total: results.length, results,
}, null, 2);

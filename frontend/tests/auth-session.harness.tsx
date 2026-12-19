import { act } from "react";
import { createRoot } from "react-dom/client";
import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import type { AuthChangeEvent, Session } from "@supabase/supabase-js";

import { supabase } from "../src/lib/supabase";
import { ApiProvider } from "../src/providers/ApiProvider";
import { SupabaseAuthProvider, useSupabaseAuth } from "../src/providers/SupabaseAuthProvider";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

type SessionReply = { data: { session: Session | null }; error: null };
type Listener = (event: AuthChangeEvent, session: Session | null) => void;

function session(id: string, token = `unit-${id}`): Session {
  return {
    access_token: token, refresh_token: "unit-refresh", token_type: "bearer", expires_in: 3600,
    user: { id, app_metadata: {}, user_metadata: {}, aud: "authenticated", created_at: "2026-01-01" },
  };
}

function assert(condition: unknown, message: string): asserts condition {
  if (!condition) throw new Error(message);
}

async function harness(check: (state: {
  auth: () => ReturnType<typeof useSupabaseAuth>;
  client: () => QueryClient;
  emit: (event: AuthChangeEvent, value: Session | null) => Promise<void>;
  resolve: (value: Session | null) => Promise<void>;
  reject: () => Promise<void>;
  queryData: () => string | undefined;
  holdQueryFor: (userId: string) => void;
  releaseQuery: () => Promise<void>;
}) => Promise<void>) {
  let resolve!: (value: SessionReply) => void;
  let reject!: (error: Error) => void;
  const initial = new Promise<SessionReply>((yes, no) => { resolve = yes; reject = no; });
  let listener: Listener | undefined;
  let latest: Session | null = null;
  let firstRead = true;
  let current!: ReturnType<typeof useSupabaseAuth>;
  let client!: QueryClient;
  let queryData: string | undefined;
  let heldUser: string | undefined;
  let releaseQuery: (() => void) | undefined;
  const originalRead = supabase.auth.getSession;
  const originalSubscribe = supabase.auth.onAuthStateChange;
  supabase.auth.getSession = async () => {
    if (firstRead) { firstRead = false; return initial; }
    return { data: { session: latest }, error: null };
  };
  supabase.auth.onAuthStateChange = ((callback: Listener) => {
    listener = callback;
    return { data: { subscription: { id: "unit", callback, unsubscribe: () => { listener = undefined; } } } };
  }) as typeof supabase.auth.onAuthStateChange;

  function Probe() {
    current = useSupabaseAuth();
    client = useQueryClient();
    queryData = useQuery({
      queryKey: ["identity-data"],
      enabled: Boolean(current.user),
      queryFn: () => {
        const userId = current.user?.id ?? "signed-out";
        return userId === heldUser
          ? new Promise<string>((resolve) => { releaseQuery = () => resolve(userId); })
          : Promise.resolve(userId);
      },
    }).data;
    return <span>{current.user?.id ?? "signed-out"}</span>;
  }

  const root = createRoot(document.getElementById("root")!);
  try {
    await act(async () => root.render(<SupabaseAuthProvider><ApiProvider><Probe /></ApiProvider></SupabaseAuthProvider>));
    await check({
      auth: () => current,
      client: () => client,
      emit: async (event, value) => {
        latest = value;
        await act(async () => { listener?.(event, value); await new Promise((resolve) => setTimeout(resolve, 5)); });
      },
      resolve: async (value) => { await act(async () => { resolve({ data: { session: value }, error: null }); }); },
      reject: async () => { await act(async () => { reject(new Error("unit restore failure")); }); },
      queryData: () => queryData,
      holdQueryFor: (userId) => { heldUser = userId; },
      releaseQuery: async () => {
        await act(async () => { releaseQuery?.(); await new Promise((resolve) => setTimeout(resolve, 5)); });
      },
    });
  } finally {
    await act(async () => root.unmount());
    supabase.auth.getSession = originalRead;
    supabase.auth.onAuthStateChange = originalSubscribe;
  }
}

const checks: Array<[string, Parameters<typeof harness>[0]]> = [
  ["newer sign-in survives stale initial session", async ({ emit, resolve, auth }) => {
    await emit("SIGNED_IN", session("new-user"));
    await resolve(session("old-user"));
    assert(auth().user?.id === "new-user", "Stale initial session overwrote the current user");
  }],
  ["sign-out survives stale initial session", async ({ emit, resolve, auth }) => {
    await emit("SIGNED_OUT", null);
    await resolve(session("old-user"));
    assert(!auth().isAuthenticated && !auth().isLoading, "Old session was resurrected after sign-out");
  }],
  ["failed restoration finishes loading", async ({ reject, auth }) => {
    await reject();
    assert(!auth().isAuthenticated && !auth().isLoading, "Failed restoration left loading unfinished");
  }],
  ["late restoration error preserves newer login", async ({ emit, reject, auth }) => {
    await emit("SIGNED_IN", session("new-user"));
    await reject();
    assert(auth().user?.id === "new-user", "Late restore error removed the newer login");
  }],
  ["account switch replaces and clears private query cache", async ({ emit, resolve, client }) => {
    await resolve(session("first"));
    const oldClient = client();
    oldClient.setQueryData(["private"], "first-user-data");
    await emit("SIGNED_IN", session("second"));
    assert(client() !== oldClient, "Account switch retained the previous query client");
    assert(client().getQueryData(["private"]) === undefined, "New account inherited private data");
    assert(oldClient.getQueryData(["private"]) === undefined, "Old private cache was not cleared");
  }],
  ["token refresh keeps identity cache and updates access token", async ({ emit, resolve, auth, client }) => {
    await resolve(session("same"));
    const oldClient = client();
    oldClient.setQueryData(["private"], "current-user-data");
    await emit("TOKEN_REFRESHED", session("same", "unit-refreshed"));
    assert(client() === oldClient, "Token refresh discarded the identity cache");
    assert(await auth().getAccessToken() === "unit-refreshed", "Access token did not refresh");
  }],
  ["logout clears cached private data", async ({ emit, resolve, client }) => {
    await resolve(session("first"));
    const oldClient = client();
    oldClient.setQueryData(["private"], "private-data");
    await emit("SIGNED_OUT", null);
    assert(client() !== oldClient && oldClient.getQueryData(["private"]) === undefined, "Logout retained private cache");
  }],
  ["pending previous-account query cannot replace new-account data", async ({ emit, resolve, holdQueryFor, releaseQuery, queryData }) => {
    holdQueryFor("first");
    await resolve(session("first"));
    await emit("SIGNED_IN", session("second"));
    await releaseQuery();
    assert(queryData() === "second", "Mounted query observer kept the previous account's client or response");
  }],
];

const results: Array<{ name: string; passed: boolean; error?: string }> = [];
for (const [name, check] of checks) {
  try {
    await harness(check);
    results.push({ name, passed: true });
  } catch (error) {
    results.push({ name, passed: false, error: error instanceof Error ? error.message : String(error) });
  }
}
document.getElementById("results")!.textContent = JSON.stringify({
  passed: results.filter((result) => result.passed).length, total: results.length, results,
}, null, 2);

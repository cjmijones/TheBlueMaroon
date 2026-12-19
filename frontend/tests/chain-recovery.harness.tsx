import { act } from "react";
import { createRoot } from "react-dom/client";
import { AxiosHeaders } from "axios";
import { api } from "../src/lib/api";
import { withChainSubmissionAvailable } from "../src/lib/chainControls";
import { createServerReservation, syncServerRecovery } from "../src/lib/serverRecovery";
import { assertActionScope, confirmSavedAction, parseChainAction, readChainAction, recoveryKey, reserveChainAction, saveChainAction, unknownTransactionHash, updateRecoveryHash, withRecoveryLock, type MintAction } from "../src/lib/chainRecovery";
import { useChainScopeGuard } from "../src/hooks/useChainRecovery";
import PendingChainAction from "../src/components/NFTS/PendingChainAction";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });
const wallet = `0x${"2".repeat(40)}` as `0x${string}`;
const action: MintAction = { kind: "mint", assetId: 7, txHash: `0x${"a".repeat(64)}`, nft: `0x${"1".repeat(40)}`, wallet, chainId: 11155111 };
const key = recoveryKey(`unit-chain-${Date.now()}`, action.chainId, wallet, "mint");
const originalAdapter = api.defaults.adapter;
const calls: string[] = [];
let responseStatus = 202;
api.defaults.adapter = async (config) => {
  calls.push(config.method ?? "unknown");
  return { data: { status: responseStatus === 202 ? "mint_submitted" : "minted" }, status: responseStatus, statusText: "unit", headers: new AxiosHeaders(), config };
};
const results: Array<{ name: string; passed: boolean; error?: string }> = [];
function assert(value: unknown, message: string): asserts value { if (!value) throw new Error(message); }
async function check(name: string, run: () => Promise<void>) {
  try { await run(); results.push({ name, passed: true }); }
  catch (error) { results.push({ name, passed: false, error: error instanceof Error ? error.message : String(error) }); }
}

await check("pending and successful confirmation use only PATCH", async () => {
  reserveChainAction(key, action);
  assert(await confirmSavedAction(action) === "pending", "202 was treated as confirmed");
  assert(parseChainAction(localStorage.getItem(key))?.txHash === action.txHash, "Pending response lost its recovery hash");
  responseStatus = 200;
  assert(await confirmSavedAction(action) === "confirmed", "Finalized response was not recognized");
  assert(calls.every((method) => method === "patch"), "Confirmation retried a submission");
});

await check("durable unresolved reservation blocks another submission", async () => {
  const reservation = { ...action, txHash: unknownTransactionHash, awaitingHash: true };
  reserveChainAction(key, reservation);
  const reloaded = parseChainAction(localStorage.getItem(key))!;
  const before = calls.length;
  let blocked = false;
  try { await confirmSavedAction(reloaded); } catch { blocked = true; }
  assert(blocked && calls.length === before, "Unresolved wallet request was resubmitted");
  await updateRecoveryHash(key, action.txHash);
  assert(parseChainAction(readChainAction(key))?.awaitingHash === false, "Manual hash recovery did not unblock confirmation");
});

await check("full storage failure after signing retains a durable block and same-tab recovery", async () => {
  reserveChainAction(key, { ...action, txHash: unknownTransactionHash, awaitingHash: true });
  const originalWrite = Storage.prototype.setItem;
  Storage.prototype.setItem = function (name, value) {
    if (name === key) throw new DOMException("unit quota", "QuotaExceededError");
    return originalWrite.call(this, name, value);
  };
  try {
    saveChainAction(key, action);
    assert(parseChainAction(localStorage.getItem(key))?.awaitingHash === true, "Cross-tab blocking record was lost");
    const current = parseChainAction(readChainAction(key));
    assert(current?.txHash === action.txHash, "Same-tab transaction hash was lost");
    await withRecoveryLock(key, async () => { await confirmSavedAction(current!); });
  } finally { Storage.prototype.setItem = originalWrite; saveChainAction(key, action); }
});

await check("full reservation failure happens before the wallet callback", async () => {
  const originalWrite = Storage.prototype.setItem;
  let walletCalls = 0;
  Storage.prototype.setItem = function (name, value) {
    if (name === key) throw new DOMException("unit quota", "QuotaExceededError");
    return originalWrite.call(this, name, value);
  };
  try {
    let reserved = false;
    try { reserveChainAction(key, action); reserved = true; } catch { reserved = false; }
    if (reserved) walletCalls += 1;
    assert(walletCalls === 0, "Wallet submission ran without durable recovery");
  } finally { Storage.prototype.setItem = originalWrite; }
});

await check("parallel tabs cannot enter the same wallet action", async () => {
  let release!: () => void;
  let entered!: () => void;
  const started = new Promise<void>((resolve) => { entered = resolve; });
  const first = withRecoveryLock(key, async () => { entered(); await new Promise<void>((resolve) => { release = resolve; }); });
  await started;
  let secondEntered = false;
  let blocked = false;
  try { await withRecoveryLock(key, async () => { secondEntered = true; }); } catch { blocked = true; }
  release(); await first;
  assert(blocked && !secondEntered, "Second tab entered a wallet action");
});

await check("recovery is scoped to user, wallet and chain", async () => {
  assert(recoveryKey("other", action.chainId, wallet, "mint") !== key, "Users share recovery state");
  let blocked = false;
  try { assertActionScope(action, 1, wallet); } catch { blocked = true; }
  assert(blocked, "Wrong chain was allowed to resume");
});

await check("scope change and unmount stop captured wallet continuations", async () => {
  const root = createRoot(document.getElementById("root")!);
  let guard!: () => void;
  function Probe({ scope }: { scope: string }) { guard = useChainScopeGuard(scope); return <span>{scope}</span>; }
  await act(async () => root.render(<Probe scope="first" />));
  const oldGuard = guard;
  await act(async () => root.render(<Probe scope="second" />));
  let blocked = false;
  try { oldGuard(); } catch { blocked = true; }
  assert(blocked, "Old account continuation was allowed");
  await act(async () => root.unmount());
  blocked = false;
  try { guard(); } catch { blocked = true; }
  assert(blocked, "Unmounted wallet continuation was allowed");
});

await check("pending UI exposes confirmation and hash repair without a new mint button", async () => {
  const root = createRoot(document.getElementById("root")!);
  await act(async () => root.render(<PendingChainAction action={action} busy={false} disabled={false} onResume={async () => confirmSavedAction(action)} onUpdateHash={async (hash) => updateRecoveryHash(key, hash)} />));
  const text = document.getElementById("root")!.textContent ?? "";
  assert(text.includes("Check confirmation") && text.includes("Save transaction hash") && !text.includes("Mint NFT"), "Pending UI offered the wrong action");
  await act(async () => root.unmount());
});

await check("wallet requests require fresh available status and current scope", async () => {
  let mode: "available" | "paused" | "invalid" | "offline" = "paused";
  let walletCalls = 0;
  let scopeCurrent = true;
  api.defaults.adapter = async (config) => {
    assert(config.url === "/chain-actions/status" && config.method === "get", "Unexpected status request");
    if (mode === "offline") throw new Error("offline");
    return { data: { submissions_available: mode === "available" ? true : mode === "paused" ? false : "true", recovery_available: true }, status: 200, statusText: "unit", headers: new AxiosHeaders(), config };
  };
  const run = () => withChainSubmissionAvailable(() => { if (!scopeCurrent) throw new Error("scope changed"); }, async () => { walletCalls++; });
  for (const next of ["paused", "invalid", "offline"] as const) {
    mode = next;
    let blocked = false;
    try { await run(); } catch { blocked = true; }
    assert(blocked && walletCalls === 0, `${next} allowed a wallet request`);
  }
  mode = "available";
  scopeCurrent = false;
  let scopeBlocked = false;
  try { await run(); } catch { scopeBlocked = true; }
  assert(scopeBlocked && walletCalls === 0, "Changed account or wallet allowed a request");
  scopeCurrent = true;
  await run();
  assert(Number(walletCalls) === 1, "Available status blocked the wallet request");
});

await check("a lost server grant is restored on another device without signing", async () => {
  saveChainAction(key, null);
  let stored: Record<string, unknown> | null = null;
  api.defaults.adapter = async (config) => {
    if (config.method === "post") {
      assert(stored === null, "A reservation was requested again");
      const body = JSON.parse(config.data);
      stored = { ...body, phase: "mint", state: "unresolved", tx_hash: null, nonce: 5, intent: { ...body.intent, metadata_uri: "https://example.test/metadata" } };
      throw new Error("lost response");
    }
    assert(config.url === "/chain-reservations/active", "Unexpected recovery request");
    return { data: { reservation: stored }, status: 200, statusText: "unit", headers: new AxiosHeaders(), config };
  };
  let failed = false;
  try { await createServerReservation(action); } catch { failed = true; }
  assert(failed && stored !== null, "Lost grant was treated as permission");
  const restored = await syncServerRecovery(key, action.chainId, wallet, "mint");
  assert(restored?.awaitingHash === true && restored.reservationId !== undefined, "Unknown server action was not restored as blocking");
  let blocked = false;
  try { await confirmSavedAction(restored); } catch { blocked = true; }
  assert(blocked, "A missing hash was allowed to continue");
});

await check("unsynced local transaction hash is saved before recovery continues", async () => {
  const saved = parseChainAction(readChainAction(key));
  assert(saved?.kind === "mint", "No restored mint");
  saveChainAction(key, { ...saved, txHash: action.txHash, awaitingHash: false });
  let hashSaved = false;
  api.defaults.adapter = async (config) => {
    if (config.method === "patch") {
      const body = JSON.parse(config.data);
      assert(body.tx_hash === action.txHash && body.previous_hash === null, "Unexpected hash replacement");
      hashSaved = true;
      return { data: {}, status: 200, statusText: "unit", headers: new AxiosHeaders(), config };
    }
    return { data: { reservation: { id: saved.reservationId, kind: "mint", phase: "mint", state: "unresolved", wallet_address: wallet, chain_id: action.chainId, tx_hash: null, nonce: 5, intent: { asset_id: action.assetId, nft: action.nft, metadata_uri: "https://example.test/metadata" } } }, status: 200, statusText: "unit", headers: new AxiosHeaders(), config };
  };
  const restored = await syncServerRecovery(key, action.chainId, wallet, "mint");
  assert(hashSaved && restored?.txHash === action.txHash, "Known local hash was lost or not synchronized");
});

await check("server-proven resolution clears local recovery without another wallet action", async () => {
  const saved = parseChainAction(readChainAction(key))!;
  api.defaults.adapter = async (config) => ({ data: config.url === "/chain-reservations/active" ? { reservation: null } : { id: saved.reservationId, state: "resolved" }, status: 200, statusText: "unit", headers: new AxiosHeaders(), config });
  assert(await syncServerRecovery(key, action.chainId, wallet, "mint") === null, "Resolved action remained active");
  assert(readChainAction(key) === null, "Resolved local action was retained");
});

saveChainAction(key, null);
api.defaults.adapter = originalAdapter;
document.getElementById("results")!.textContent = JSON.stringify({ passed: results.filter((result) => result.passed).length, total: results.length, results }, null, 2);

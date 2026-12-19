import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { useSupabaseAuth } from "../providers/SupabaseAuthProvider";
import { forgetMemoryRecovery, parseChainAction, readChainAction, recoveryEvent, recoveryKey, type ChainAction } from "../lib/chainRecovery";
import { syncServerRecovery } from "../lib/serverRecovery";
import { withRecoveryLock } from "../lib/chainRecovery";

function subscribe(listener: () => void) {
  const storageChanged = (event: StorageEvent) => { if (event.key) forgetMemoryRecovery(event.key); listener(); };
  window.addEventListener("storage", storageChanged);
  window.addEventListener(recoveryEvent, listener);
  return () => {
    window.removeEventListener("storage", storageChanged);
    window.removeEventListener(recoveryEvent, listener);
  };
}

export function useChainScopeGuard(key: string | null) {
  const current = useRef(key);
  current.current = key;
  useEffect(() => {
    current.current = key;
    return () => { current.current = null; };
  }, [key]);
  return useCallback(() => {
    if (!key || current.current !== key) throw new Error("Account, wallet or network changed. Resume from the original account.");
  }, [key]);
}

export function useChainRecovery(kind: ChainAction["kind"], chainId: number, wallet?: string) {
  const { user } = useSupabaseAuth();
  const key = user && wallet ? recoveryKey(user.id, chainId, wallet, kind) : null;
  const [server, setServer] = useState<{ key: string | null; ready: boolean; error: string | null }>({ key: null, ready: false, error: null });
  useEffect(() => {
    let current = true;
    const load = () => {
      if (!key || !wallet) return;
      void withRecoveryLock(key, () => syncServerRecovery(key, chainId, wallet, kind)).then(() => {
        if (current) setServer({ key, ready: true, error: null });
      }).catch((error) => {
        if (error instanceof Error && error.message === "This action is already open in another tab.") return;
        if (current) setServer({ key, ready: false, error: "Server recovery is unavailable or an action is open in another tab. Reload before signing." });
      });
    };
    load();
    const retry = window.setInterval(load, 15_000);
    window.addEventListener("focus", load);
    return () => { current = false; window.clearInterval(retry); window.removeEventListener("focus", load); };
  }, [key, wallet, chainId, kind]);
  const raw = useSyncExternalStore(subscribe, () => {
    try { return key ? readChainAction(key) : null; }
    catch { return "unavailable"; }
  }, () => null);
  return useMemo(() => {
    try {
      const action = parseChainAction(raw);
      if (action && (action.kind !== kind || action.chainId !== chainId || action.wallet.toLowerCase() !== wallet?.toLowerCase())) {
        throw new Error("Saved transaction does not match the connected account.");
      }
      return { key, action, error: server.key !== key || !server.ready ? server.error ?? "Loading server transaction recovery." : null };
    } catch (error) {
      return { key, action: null, error: error instanceof Error ? error.message : "Transaction recovery is unavailable." };
    }
  }, [raw, key, kind, chainId, wallet, server]);
}

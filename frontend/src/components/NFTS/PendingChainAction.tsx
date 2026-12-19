import { getExplorerTxUrl } from "../../lib/mintTransaction";
import type { ChainAction } from "../../lib/chainRecovery";
import { useState } from "react";

export default function PendingChainAction({ action, busy, disabled, onResume, onUpdateHash }: {
  action: ChainAction; busy: boolean; disabled: boolean; onResume: () => Promise<unknown>;
  onUpdateHash: (hash: string) => Promise<void>;
}) {
  const [hash, setHash] = useState("");
  const [error, setError] = useState<string | null>(null);
  const approval = action.kind === "vault" && action.step === "approval";
  const canRepairHash = !action.reservationId || action.awaitingHash;
  return <div role="status" className="space-y-3 rounded-lg bg-blue-50 p-3 text-sm text-blue-900 dark:bg-blue-900/30 dark:text-blue-100">
    <p>{action.awaitingHash ? "This action is reserved, but no transaction hash is saved. Check your wallet history before continuing; do not submit again." : approval ? "NFT approval is saved. Resume to check it and continue vault creation." : "Your transaction is saved. Chain finality can take several minutes. Check again in about 15 seconds; no new wallet transaction will be sent."}</p>
    {!action.awaitingHash && <a className="block underline" href={getExplorerTxUrl(action.chainId, action.txHash)} target="_blank" rel="noreferrer">View saved transaction</a>}
    <button type="button" disabled={busy || disabled || action.awaitingHash} onClick={() => { void onResume().catch(() => undefined); }}
      className="rounded-lg border px-3 py-2 disabled:opacity-50">
      {busy ? "Checking transaction..." : approval ? "Resume vault creation" : "Check confirmation"}
    </button>
    {canRepairHash ? <details open={action.awaitingHash}>
      <summary>{action.reservationId ? "Recover a missing transaction hash" : "Recover a missing or replaced transaction hash"}</summary>
      <label className="block">Transaction hash<input aria-label="Recovery transaction hash" value={hash} onChange={(event) => setHash(event.target.value)} disabled={busy || disabled} className="block w-full rounded border p-2 text-gray-900" /></label>
      <button type="button" disabled={busy || disabled} onClick={() => { setError(null); void onUpdateHash(hash.trim()).then(() => setHash("")).catch((cause) => setError(cause instanceof Error ? cause.message : "Unable to save transaction hash.")); }}>Save transaction hash</button>
      {error && <p role="alert">{error}</p>}
    </details> : <p>If your wallet replaced this transaction, keep both hashes for operator reconciliation.</p>}
  </div>;
}

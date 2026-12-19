import { api } from "./api";
import { parseChainAction, readChainAction, reserveChainAction, saveChainAction, unknownTransactionHash, type ChainAction, type VaultAction } from "./chainRecovery";

type Reservation = {
  id: string; wallet_address: string; chain_id: number; kind: "mint" | "vault";
  phase: "mint" | "approval" | "deployment"; state: "unresolved" | "resolved";
  tx_hash: string | null; intent: Record<string, unknown>; nonce: number;
};

function fromReservation(record: Reservation): ChainAction {
  if (!record || record.state !== "unresolved" || (record.kind === "mint" ? record.phase !== "mint" : record.kind !== "vault" || !["approval", "deployment"].includes(record.phase))) throw new Error("Invalid server reservation state.");
  const intent = record.intent;
  return parseChainAction(JSON.stringify({
    reservationId: record.id, chainId: record.chain_id, wallet: record.wallet_address,
    nonce: record.nonce,
    txHash: record.tx_hash ?? unknownTransactionHash, awaitingHash: record.tx_hash === null,
    ...(record.kind === "mint" ? { kind: "mint", assetId: intent.asset_id, nft: intent.nft, tokenUri: intent.metadata_uri } : {
      kind: "vault", step: record.phase, predictedVault: intent.predicted_vault, factory: intent.factory,
      input: { nft: intent.nft, tokenId: intent.token_id, shares: intent.shares, name: intent.name, symbol: intent.symbol, ...(intent.round_price === null ? {} : { roundPrice: intent.round_price }) },
    }),
  }))!;
}

function sameIntent(a: ChainAction, b: ChainAction): boolean {
  if (a.kind !== b.kind || a.chainId !== b.chainId || a.wallet.toLowerCase() !== b.wallet.toLowerCase()) return false;
  if (a.kind === "mint" && b.kind === "mint") return a.assetId === b.assetId && a.nft.toLowerCase() === b.nft.toLowerCase() && a.tokenUri === b.tokenUri;
  return a.kind === "vault" && b.kind === "vault" && a.factory?.toLowerCase() === b.factory?.toLowerCase() && a.predictedVault.toLowerCase() === b.predictedVault.toLowerCase()
    && a.input.nft.toLowerCase() === b.input.nft.toLowerCase() && a.input.tokenId === b.input.tokenId && a.input.shares === b.input.shares
    && a.input.name === b.input.name && a.input.symbol === b.input.symbol && a.input.roundPrice === b.input.roundPrice;
}

export async function syncServerRecovery(key: string, chainId: number, wallet: string, kind: ChainAction["kind"]) {
  const local = parseChainAction(readChainAction(key));
  const { data } = await api.get<{ reservation: Reservation | null }>("/chain-reservations/active", {
    params: { chain_id: chainId, wallet_address: wallet, kind }, headers: { "Cache-Control": "no-cache" },
  });
  if (!data || !("reservation" in data)) throw new Error("Invalid server recovery response.");
  if (data.reservation === null) {
    if (local?.reservationId) {
      const response = await api.get<Reservation>(`/chain-reservations/${local.reservationId}`, { headers: { "Cache-Control": "no-cache" } });
      if (response.data.id !== local.reservationId || response.data.state !== "resolved") throw new Error("Server recovery state is inconsistent. Keep the saved action.");
      saveChainAction(key, null);
      return null;
    }
    return local;
  }
  const remote = fromReservation(data.reservation);
  if (remote.chainId !== chainId || remote.wallet.toLowerCase() !== wallet.toLowerCase() || remote.kind !== kind) throw new Error("Server recovery belongs to another scope.");
  if (local && local.reservationId !== remote.reservationId) throw new Error("Local and server recovery records conflict. Reconcile them before signing.");
  if (local && !sameIntent(local, remote)) throw new Error("Saved action details conflict with the server. Reconcile them before signing.");
  const samePhase = local && (local.kind === "mint" || (remote.kind === "vault" && local.step === remote.step));
  if (samePhase && !local.awaitingHash && remote.awaitingHash) {
    await saveServerHash(local);
    return local;
  }
  if (samePhase && !local.awaitingHash && !remote.awaitingHash && local.txHash !== remote.txHash) throw new Error("Saved transaction hashes conflict. Reconcile them before signing.");
  reserveChainAction(key, remote);
  return remote;
}

export async function createServerReservation(action: ChainAction): Promise<ChainAction> {
  const id = crypto.randomUUID();
  const intent = action.kind === "mint" ? { asset_id: action.assetId, nft: action.nft } : {
    nft: action.input.nft, token_id: action.input.tokenId, shares: action.input.shares,
    predicted_vault: action.predictedVault, name: action.input.name ?? "BMN", symbol: action.input.symbol ?? "BMNS", round_price: action.input.roundPrice ?? null,
  };
  const response = await api.post<Reservation>("/chain-reservations/", { id, wallet_address: action.wallet, chain_id: action.chainId, kind: action.kind, intent });
  if (response.status !== 201 || response.data.id !== id || response.data.state !== "unresolved" || response.data.tx_hash !== null) throw new Error("No fresh signing reservation was granted. Check recovery.");
  const reserved = fromReservation(response.data);
  if (reserved.kind !== action.kind || reserved.chainId !== action.chainId || reserved.wallet.toLowerCase() !== action.wallet.toLowerCase()) throw new Error("Signing reservation does not match this action.");
  if (reserved.kind === "mint" && action.kind === "mint" && (reserved.assetId !== action.assetId || reserved.nft.toLowerCase() !== action.nft.toLowerCase())) throw new Error("Reserved mint differs from the intended asset.");
  if (reserved.kind === "vault" && action.kind === "vault" && (reserved.predictedVault.toLowerCase() !== action.predictedVault.toLowerCase() || reserved.input.nft.toLowerCase() !== action.input.nft.toLowerCase() || reserved.input.tokenId !== action.input.tokenId || reserved.input.shares !== action.input.shares)) throw new Error("Reserved vault differs from the intended asset.");
  return reserved;
}

export async function saveServerHash(action: ChainAction, previousHash: string | null = null) {
  if (!action.reservationId || action.awaitingHash) return;
  await api.patch(`/chain-reservations/${action.reservationId}/hash`, {
    phase: action.kind === "mint" ? "mint" : action.step, tx_hash: action.txHash, previous_hash: previousHash,
  });
}

export async function grantDeployment(action: VaultAction): Promise<VaultAction> {
  if (!action.reservationId) throw new Error("This legacy approval needs operator reconciliation before another wallet request.");
  const response = await api.post<Reservation>(`/chain-reservations/${action.reservationId}/deployment`, { approval_hash: action.txHash });
  if (response.status !== 201 || response.data.phase !== "deployment" || response.data.tx_hash !== null) throw new Error("No fresh deployment reservation was granted. Check recovery.");
  const next = fromReservation(response.data);
  if (next.kind !== "vault" || next.reservationId !== action.reservationId) throw new Error("Invalid deployment reservation.");
  return next;
}

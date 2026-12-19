import { isAxiosError } from "axios";
import { api } from "./api";
import { toast } from "sonner";

export type VaultInput = {
  nft: `0x${string}`;
  tokenId: number;
  shares: number;
  name?: string;
  symbol?: string;
  roundPrice?: number;
};

type BaseAction = { chainId: number; wallet: `0x${string}`; txHash: `0x${string}`; awaitingHash?: boolean; reservationId?: string; nonce?: number };
export type MintAction = BaseAction & { kind: "mint"; assetId: number; nft: `0x${string}`; tokenUri?: string };
export type VaultAction = BaseAction & {
  kind: "vault"; step: "approval" | "deployment"; predictedVault: `0x${string}`; input: VaultInput; factory?: `0x${string}`;
};
export type ChainAction = MintAction | VaultAction;

const addressPattern = /^0x[a-fA-F0-9]{40}$/;
const hashPattern = /^0x[a-fA-F0-9]{64}$/;
export const recoveryEvent = "bluemaroon-chain-recovery";
export const unknownTransactionHash = `0x${"0".repeat(64)}` as `0x${string}`;
const memoryRecovery = new Map<string, string | null>();

export function readChainAction(key: string): string | null {
  return memoryRecovery.has(key) ? memoryRecovery.get(key)! : localStorage.getItem(key);
}

export function validVaultInput(input: VaultInput): boolean {
  return addressPattern.test(input.nft) && Number.isSafeInteger(input.tokenId) && input.tokenId >= 0
    && Number.isSafeInteger(input.shares) && input.shares > 0
    && (input.roundPrice === undefined || (Number.isFinite(input.roundPrice) && input.roundPrice >= 0));
}

export function recoveryKey(userId: string, chainId: number, wallet: string, kind: ChainAction["kind"]) {
  return `bluemaroon:chain:v1:${userId}:${chainId}:${wallet.toLowerCase()}:${kind}`;
}

export function parseChainAction(raw: string | null): ChainAction | null {
  if (raw === null) return null;
  const value = JSON.parse(raw);
  if (value?.reservationId !== undefined && !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(value.reservationId)) throw new Error("Invalid server reservation.");
  if (value?.reservationId && (!Number.isSafeInteger(value.nonce) || value.nonce < 0)) throw new Error("Invalid reserved transaction nonce.");
  if (value?.reservationId && (value.kind === "mint" ? typeof value.tokenUri !== "string" || !value.tokenUri : !addressPattern.test(value.factory))) throw new Error("Incomplete server reservation.");
  if (value?.awaitingHash !== undefined && typeof value.awaitingHash !== "boolean") throw new Error("Invalid saved transaction state.");
  if (!value || ![1, 11155111].includes(value.chainId) || !addressPattern.test(value.wallet) || !hashPattern.test(value.txHash)) {
    throw new Error("Saved transaction recovery data is invalid. Reconcile it before submitting another transaction.");
  }
  if (value.kind === "mint" && Number.isSafeInteger(value.assetId) && value.assetId > 0 && addressPattern.test(value.nft)) return value;
  if (value.kind === "vault" && ["approval", "deployment"].includes(value.step) && addressPattern.test(value.predictedVault)) {
    const input = value.input;
    if (input && addressPattern.test(input.nft) && Number.isSafeInteger(input.tokenId) && input.tokenId >= 0
      && Number.isSafeInteger(input.shares) && input.shares > 0
      && (input.roundPrice === undefined || (Number.isFinite(input.roundPrice) && input.roundPrice >= 0))
      && (input.name === undefined || typeof input.name === "string")
      && (input.symbol === undefined || typeof input.symbol === "string")) return value;
  }
  throw new Error("Saved transaction recovery data is invalid. Reconcile it before submitting another transaction.");
}

export function saveChainAction(key: string, action: ChainAction | null) {
  const serialized = action ? JSON.stringify(action) : null;
  try {
    if (serialized !== null) localStorage.setItem(key, serialized);
    else localStorage.removeItem(key);
    memoryRecovery.delete(key);
  } catch {
    memoryRecovery.set(key, serialized);
    toast.warning("Browser storage failed. Keep this page open while the saved transaction is reconciled.");
  }
  window.dispatchEvent(new Event(recoveryEvent));
}

export function reserveChainAction(key: string, action: ChainAction) {
  const serialized = JSON.stringify(action);
  localStorage.setItem(key, serialized);
  if (localStorage.getItem(key) !== serialized) throw new Error("Unable to reserve transaction recovery state.");
  memoryRecovery.delete(key);
  window.dispatchEvent(new Event(recoveryEvent));
}

export function isWalletRejection(error: unknown): boolean {
  let current = error;
  for (let depth = 0; depth < 10 && current && typeof current === "object"; depth++) {
    if ("code" in current && current.code === 4001) return true;
    current = "cause" in current ? current.cause : null;
  }
  return false;
}

export function forgetMemoryRecovery(key: string) { memoryRecovery.delete(key); }

export async function updateRecoveryHash(key: string, txHash: string) {
  if (!hashPattern.test(txHash) || txHash === unknownTransactionHash) throw new Error("Enter the transaction hash from your wallet.");
  return withRecoveryLock(key, async () => {
    const action = parseChainAction(readChainAction(key));
    if (!action) throw new Error("No saved transaction is available.");
    const updated = { ...action, txHash: txHash as `0x${string}`, awaitingHash: false };
    if (action.reservationId) {
      const { saveServerHash } = await import("./serverRecovery");
      await saveServerHash(updated, action.awaitingHash ? null : action.txHash);
    }
    reserveChainAction(key, updated);
  });
}

export function assertActionScope(action: ChainAction, chainId: number, wallet: string) {
  if (action.chainId !== chainId || action.wallet.toLowerCase() !== wallet.toLowerCase()) throw new Error("Saved transaction does not match the connected wallet and chain.");
}

export async function withRecoveryLock<T>(key: string, callback: () => Promise<T>): Promise<T> {
  if (!readChainAction(key)) {
    localStorage.setItem(`${key}:probe`, "1");
    localStorage.removeItem(`${key}:probe`);
  }
  if (!navigator.locks) throw new Error("This browser cannot safely track pending transactions.");
  return navigator.locks.request(key, { ifAvailable: true }, async (lock) => {
    if (!lock) throw new Error("This action is already open in another tab.");
    return callback();
  });
}

export function isConfirmedRevert(error: unknown): boolean {
  return error instanceof VerifiedRevertError || (isAxiosError(error) && error.response?.data?.detail?.code === "transaction_reverted");
}

export class VerifiedRevertError extends Error {}

export async function confirmSavedAction(action: MintAction | VaultAction): Promise<"pending" | "confirmed"> {
  if (action.awaitingHash) throw new Error("Recover the transaction hash from your wallet before continuing. Do not submit again.");
  if (action.kind === "vault" && action.step !== "deployment") throw new Error("Vault approval must finish first.");
  if (action.reservationId) {
    const response = await api.post(`/chain-reservations/${action.reservationId}/reconcile`);
    if (response.data?.status === "pending") return "pending";
    if (response.data?.status === "reverted") throw new VerifiedRevertError("The saved transaction was verified as reverted.");
    if (response.data?.status !== "confirmed") throw new Error("Server recovery is unavailable. Keep the saved transaction.");
    return "confirmed";
  }
  const response = action.kind === "mint"
    ? await api.patch(`/nfts/assets/${action.assetId}/minted`, {
      tx_hash: action.txHash, status: "minted", chain_id: action.chainId,
      nft_contract: action.nft, owner_wallet_address: action.wallet,
    })
    : await api.patch(`/fractional/${action.predictedVault}`, { tx_hash: action.txHash });
  if (response.status === 202) return "pending";
  const expected = action.kind === "mint" ? "minted" : "active";
  if (response.data?.status !== expected) throw new Error("Transaction confirmation is unavailable. Keep the saved transaction and check again.");
  return "confirmed";
}

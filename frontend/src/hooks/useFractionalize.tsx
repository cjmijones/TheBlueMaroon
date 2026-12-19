import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { useAccount, useChainId, usePublicClient, useWriteContract } from "wagmi";
import { toast } from "sonner";
import VAULT_FACTORY_ABI from "../abi/VaultFactory.json";
import NFT_ABI from "../abi/BluemaroonNFT.json";
import { CHAINS } from "../lib/addresses";
import { api } from "../lib/api";
import { withChainSubmissionAvailable } from "../lib/chainControls";
import { fractionalizeStageLabels, type FractionalizeStage } from "../lib/fractionalTransaction";
import { assertActionScope, confirmSavedAction, isConfirmedRevert, reserveChainAction, saveChainAction, unknownTransactionHash, updateRecoveryHash, validVaultInput, VerifiedRevertError, withRecoveryLock, type VaultAction, type VaultInput } from "../lib/chainRecovery";
import { createServerReservation, grantDeployment, saveServerHash, syncServerRecovery } from "../lib/serverRecovery";
import { useCreatorReadiness } from "./useCreatorReadiness";
import { useChainRecovery, useChainScopeGuard } from "./useChainRecovery";

export function useFractionalize() {
  const { address: wallet } = useAccount();
  const chainId = useChainId();
  const publicClient = usePublicClient();
  const { writeContractAsync } = useWriteContract();
  const creatorReadiness = useCreatorReadiness();
  const recovery = useChainRecovery("vault", chainId, wallet);
  const guardScope = useChainScopeGuard(recovery.key);
  const [stage, setStage] = useState<FractionalizeStage>("idle");
  const cfg = CHAINS[chainId as keyof typeof CHAINS];
  const errorMsg = recovery.error ?? (!creatorReadiness.canUseCreatorActions ? creatorReadiness.message : !cfg?.factory || !publicClient ? "Vault creation is unavailable on this chain." : null);
  const isReady = errorMsg === null;

  async function record(action: VaultAction, status: "submitted" | "mined" | "failed") {
    try {
      await api.post("/transactions/", { hash: action.txHash, wallet_address: action.wallet, chain_id: action.chainId,
        method: action.step === "approval" ? "approve_nft" : "create_fractional_vault", status,
        payload_json: { nft_contract: action.input.nft, token_id: action.input.tokenId, shares: action.input.shares, vault: action.predictedVault } });
    } catch { toast.warning("Transaction history could not be updated. The saved action can still be resumed."); }
  }

  const mutation = useMutation({
    mutationFn: async (input: VaultInput | null) => {
      if (!isReady || !recovery.key || !wallet || !publicClient) throw new Error(errorMsg ?? "Connect the linked wallet first.");
      const key = recovery.key;
      return withRecoveryLock(key, async () => {
        guardScope();
        const saved = await syncServerRecovery(key, chainId, wallet, "vault");
        guardScope();
        let action: VaultAction;
        if (saved) {
          if (saved.kind !== "vault") throw new Error("Invalid vault recovery record.");
          assertActionScope(saved, chainId, wallet);
          action = saved;
        } else {
          if (!input) throw new Error("No pending vault is saved.");
          if (!validVaultInput(input)) throw new Error("Use a valid NFT, token ID, share count and price.");
          setStage("checking_vault");
          const predictedVault = await publicClient.readContract({ abi: VAULT_FACTORY_ABI, address: cfg.factory!, functionName: "predictVault", args: [input.nft, BigInt(input.tokenId), wallet] }) as `0x${string}`;
          const bytecode = await publicClient.getBytecode({ address: predictedVault });
          if (bytecode && bytecode !== "0x") throw new Error("Vault already exists for this NFT.");
          const reserved = await createServerReservation({ kind: "vault", step: "approval", txHash: unknownTransactionHash, wallet, chainId, input, predictedVault, awaitingHash: true }) as VaultAction;
          reserveChainAction(key, reserved);
          action = await withChainSubmissionAvailable(guardScope, async () => {
            setStage("approving_nft");
            const txHash = await writeContractAsync({ abi: NFT_ABI, address: input.nft, account: wallet, functionName: "approve", args: [predictedVault, BigInt(input.tokenId)], chainId, nonce: reserved.nonce });
            return { ...reserved, txHash, awaitingHash: false };
          });
          saveChainAction(key, action);
          await saveServerHash(action);
          guardScope();
          await record(action, "submitted");
        }
        if (action.step === "approval") {
          if (action.awaitingHash) throw new Error("Recover the approval hash from your wallet before continuing. Do not submit again.");
          if (!action.reservationId) throw new Error("This legacy approval requires reconciliation before another wallet request.");
          setStage("approval_submitted");
          const proof = await api.post(`/chain-reservations/${action.reservationId}/reconcile`);
          guardScope();
          if (proof.data?.status === "pending") { setStage("awaiting_finality"); return { pending: true }; }
          if (proof.data?.status === "reverted") {
            saveChainAction(key, null);
            await record(action, "failed");
            throw new VerifiedRevertError("NFT approval was verified as reverted.");
          }
          if (proof.data?.status !== "approval_confirmed") throw new Error("Approval could not be verified. Keep the saved transaction.");
          await record(action, "mined");
          setStage("creating_draft");
          await api.post("/fractional/", { nft_contract: action.input.nft, token_id: action.input.tokenId, shares: action.input.shares,
            chain_id: action.chainId, round_price: action.input.roundPrice ?? null, creator_wallet_address: action.wallet, predicted_vault: action.predictedVault, reservation_id: action.reservationId });
          const approval = action;
          const reserved = await grantDeployment(approval);
          reserveChainAction(key, reserved);
          action = await withChainSubmissionAvailable(guardScope, async () => {
            setStage("opening_wallet");
            const txHash = await writeContractAsync({ abi: VAULT_FACTORY_ABI, address: reserved.factory!, account: reserved.wallet, functionName: "createVault", chainId: reserved.chainId, nonce: reserved.nonce,
              args: [reserved.input.nft, BigInt(reserved.input.tokenId), BigInt(reserved.input.shares), reserved.input.name ?? "BMN", reserved.input.symbol ?? "BMNS"] });
            return { ...reserved, txHash, awaitingHash: false };
          });
          saveChainAction(key, action);
          await saveServerHash(action);
          guardScope();
          await record(action, "submitted");
        }
        setStage("finalizing_listing");
        guardScope();
        try {
          if (await confirmSavedAction(action) === "pending") {
            setStage("awaiting_finality");
            return { pending: true };
          }
        } catch (error) {
          if (isConfirmedRevert(error)) { saveChainAction(key, null); await record(action, "failed"); }
          throw error;
        }
        saveChainAction(key, null);
        await record(action, "mined");
        setStage("active");
        toast.success("Vault creation finalized");
        return { pending: false };
      });
    },
    onError(error) {
      setStage(recovery.action ? "awaiting_finality" : "failed");
      toast.error("Vault confirmation needs attention", { description: error instanceof Error ? error.message : "Keep the saved transaction and check again." });
    },
  });
  return { ...mutation, stage, stageLabel: fractionalizeStageLabels[stage], errorMsg, isReady,
    walletControl: creatorReadiness.walletState, creatorReadiness, pendingAction: recovery.action,
    updateSavedHash: async (hash: string) => { guardScope(); if (recovery.key) await updateRecoveryHash(recovery.key, hash); },
    resumePending: () => mutation.mutateAsync(null) };
}

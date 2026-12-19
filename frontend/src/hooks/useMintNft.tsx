import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { useAccount, useChainId, useWriteContract } from "wagmi";
import { toast } from "sonner";
import NFT_ABI from "../abi/BluemaroonNFT.json";
import { CHAINS } from "../lib/addresses";
import { api } from "../lib/api";
import { withChainSubmissionAvailable } from "../lib/chainControls";
import { mintStageLabels, getExplorerTxUrl, type MintStage } from "../lib/mintTransaction";
import { assertActionScope, confirmSavedAction, isConfirmedRevert, reserveChainAction, saveChainAction, unknownTransactionHash, updateRecoveryHash, withRecoveryLock, type MintAction } from "../lib/chainRecovery";
import { createServerReservation, saveServerHash, syncServerRecovery } from "../lib/serverRecovery";
import { normalizeMintError } from "../components/NFTS/mintValidation";
import { useCreatorReadiness } from "./useCreatorReadiness";
import { useChainRecovery, useChainScopeGuard } from "./useChainRecovery";

type MintResponse = { asset_id: number; token_uri: string; image_url: string };

export function useMintNft() {
  const { address } = useAccount();
  const chainId = useChainId();
  const { writeContractAsync } = useWriteContract();
  const creatorReadiness = useCreatorReadiness();
  const recovery = useChainRecovery("mint", chainId, address);
  const guardScope = useChainScopeGuard(recovery.key);
  const [stage, setStage] = useState<MintStage>("idle");
  const cfg = CHAINS[chainId as keyof typeof CHAINS];
  const errorMsg = recovery.error ?? (!creatorReadiness.canUseCreatorActions ? creatorReadiness.message : !cfg?.nft ? "NFT contract is unavailable on this chain." : null);
  const isReady = errorMsg === null;

  async function record(action: MintAction, status: "submitted" | "mined" | "failed") {
    try {
      await api.post("/transactions/", { hash: action.txHash, wallet_address: action.wallet, chain_id: action.chainId,
        method: "mint_nft", status, payload_json: { asset_id: action.assetId, nft_contract: action.nft } });
    } catch { toast.warning("Transaction history could not be updated. The saved mint can still be checked."); }
  }

  const mutation = useMutation({
    mutationFn: async (form: FormData | null) => {
      if (!isReady || !recovery.key || !address) throw new Error(errorMsg ?? "Connect the linked wallet first.");
      const key = recovery.key;
      return withRecoveryLock(key, async () => {
        guardScope();
        const saved = await syncServerRecovery(key, chainId, address, "mint");
        guardScope();
        let action: MintAction;
        if (saved) {
          if (saved.kind !== "mint") throw new Error("Invalid mint recovery record.");
          assertActionScope(saved, chainId, address);
          action = saved;
        } else {
          if (!form) throw new Error("No pending mint is saved.");
          setStage("uploading_metadata");
          form.set("chain_id", String(chainId));
          form.set("nft_contract", cfg.nft!);
          form.set("owner_wallet_address", address);
          const { data } = await api.post<MintResponse>("/nfts/metadata", form, { headers: { "Content-Type": "multipart/form-data", "X-Chain-Recovery": "1" } });
          const reserved = await createServerReservation({ kind: "mint", assetId: data.asset_id, nft: cfg.nft!, txHash: unknownTransactionHash, wallet: address, chainId, awaitingHash: true }) as MintAction;
          reserveChainAction(key, reserved);
          action = await withChainSubmissionAvailable(guardScope, async () => {
            setStage("opening_wallet");
            const txHash = await writeContractAsync({ abi: NFT_ABI, address: reserved.nft, account: address, functionName: "mint", args: [reserved.tokenUri!], chainId, nonce: reserved.nonce });
            return { ...reserved, txHash, awaitingHash: false };
          });
          saveChainAction(key, action);
          await saveServerHash(action);
          guardScope();
          await record(action, "submitted");
        }
        setStage("confirming");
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
        setStage("mined");
        toast.success("NFT mint finalized", { description: <a href={getExplorerTxUrl(action.chainId, action.txHash)} target="_blank" rel="noreferrer">View transaction</a> });
        return { pending: false };
      });
    },
    onError(error) {
      setStage(recovery.action ? "awaiting_finality" : "failed");
      toast.error("Mint confirmation needs attention", { description: normalizeMintError(error) });
    },
  });

  return { ...mutation, isReady, errorMsg, stage, stageLabel: mintStageLabels[stage],
    walletControl: creatorReadiness.walletState, creatorReadiness, pendingAction: recovery.action,
    updateSavedHash: async (hash: string) => { guardScope(); if (recovery.key) await updateRecoveryHash(recovery.key, hash); },
    resumePending: () => mutation.mutateAsync(null) };
}

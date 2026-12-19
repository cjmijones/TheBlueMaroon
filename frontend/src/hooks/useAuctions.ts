import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AxiosError } from "axios";
import { api } from "../lib/api";

export type PublicAuction = {
  offering_id: string;
  status: "not_open" | "open" | "closed_funded" | "closed_failed";
  fraction_supply: number | null;
  payment_asset_label: string | null;
  payment_decimals: number | null;
  min_target: string | null;
  max_raise: string | null;
  funding_fee_bps: number | null;
  funding_deadline: string | null;
  terms_hash: string | null;
  active_bid_count: number;
  total_active_quantity: number;
  total_active_secured: string | null;
  opened_at: string | null;
  target_reached_at: string | null;
  closed_at: string | null;
  gross_accepted: string | null;
  platform_fee: string | null;
  creator_net_proceeds: string | null;
  remaining_fractions: number | null;
};

export type AuctionBidItem = {
  id: string;
  offering_id: string;
  offering_title: string | null;
  wallet_address: string;
  accepted_terms_hash: string;
  quantity: number;
  unit_price: string;
  secured_funds: string;
  payment_asset_label: string;
  priority: number;
  funding_mode: string;
  funding_reference: string;
  status: "active" | "cancelled" | "allocated" | "refund_due";
  allocated_quantity: number | null;
  accepted_principal: string | null;
  refund_due: string | null;
  tokens_locked: boolean;
  auction_status: "open" | "closed_funded" | "closed_failed";
  created_at: string;
  updated_at: string;
};

export type OpenAuctionPayload = {
  fraction_supply: number;
  payment_decimals: number;
  funding_fee_bps: number;
};

export type PlaceBidPayload = {
  quantity: number;
  unit_price: string;
  wallet_address: string;
  accepted_terms_hash: string;
  funding_reference?: string;
};

export type ReplaceBidPayload = {
  offeringId: string;
  bidId: string;
  quantity: number;
  unit_price: string;
  wallet_address?: string;
  funding_reference?: string;
};

export type BuyerAssetSummary = {
  payment_asset_label: string;
  active_held: string;
  allocated_principal: string;
  refund_due: string;
  claimable_payouts: string;
  held_ineligible_payouts: string;
  claimed_payouts: string;
  allocated_fractions: number;
};

function baseUrl() {
  const raw = import.meta.env.VITE_API_DEV_URL?.replace(/\/+$/, "");
  return raw ? (raw.endsWith("/api") ? raw : `${raw}/api`) : "/api";
}

export function extractApiError(error: unknown, fallback: string): string {
  if (error instanceof AxiosError) {
    const detail = error.response?.data?.detail;
    if (typeof detail === "string" && detail.trim()) return detail;
  }
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

export function usePublicAuction(offeringId: string) {
  return useQuery({
    queryKey: ["public-auction", offeringId],
    queryFn: async ({ signal }): Promise<PublicAuction> => {
      const response = await fetch(`${baseUrl()}/public/offerings/${encodeURIComponent(offeringId)}/auction`, {
        signal,
        credentials: "omit",
        cache: "no-store",
        headers: { Accept: "application/json" },
      });
      if (response.status === 404) {
        return {
          offering_id: offeringId,
          status: "not_open",
          fraction_supply: null,
          payment_asset_label: null,
          payment_decimals: null,
          min_target: null,
          max_raise: null,
          funding_fee_bps: null,
          funding_deadline: null,
          terms_hash: null,
          active_bid_count: 0,
          total_active_quantity: 0,
          total_active_secured: null,
          opened_at: null,
          target_reached_at: null,
          closed_at: null,
          gross_accepted: null,
          platform_fee: null,
          creator_net_proceeds: null,
          remaining_fractions: null,
        };
      }
      if (!response.ok) {
        throw new Error(`Unable to load auction status (${response.status})`);
      }
      return response.json() as Promise<PublicAuction>;
    },
    retry: false,
  });
}

export function useMyBids(enabled = true) {
  return useQuery({
    queryKey: ["my-auction-bids"],
    enabled,
    queryFn: async () => {
      const { data } = await api.get<{ items: AuctionBidItem[] }>("/auctions/my-bids");
      return data.items;
    },
  });
}

export function useMyFundingSummary(enabled = true) {
  return useQuery({
    queryKey: ["my-funding-summary"],
    enabled,
    queryFn: async () => {
      const { data } = await api.get<{ by_asset: BuyerAssetSummary[] }>("/auctions/my-summary");
      return data.by_asset;
    },
  });
}

export function useLinkedWallets(userId: string | undefined, enabled: boolean) {
  return useQuery({
    queryKey: ["auction-linked-wallets", userId],
    enabled: Boolean(userId) && enabled,
    queryFn: async () => {
      const { data } = await api.get<{ address: string; is_primary: boolean }[]>("/wallets/");
      return data;
    },
  });
}

export function useOpenAuction(offeringId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: OpenAuctionPayload) => {
      const { data } = await api.post<PublicAuction>(`/offerings/${encodeURIComponent(offeringId)}/auction`, payload);
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["public-auction", offeringId] });
    },
  });
}

export function usePlaceBid(offeringId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: PlaceBidPayload) => {
      const { data } = await api.post<AuctionBidItem>(`/offerings/${encodeURIComponent(offeringId)}/auction/bids`, payload);
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["public-auction", offeringId] });
      void queryClient.invalidateQueries({ queryKey: ["my-auction-bids"] });
      void queryClient.invalidateQueries({ queryKey: ["my-funding-summary"] });
    },
  });
}

export function useCancelBid() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ offeringId, bidId }: { offeringId: string; bidId: string }) => {
      const { data } = await api.post<AuctionBidItem>(
        `/offerings/${encodeURIComponent(offeringId)}/auction/bids/${encodeURIComponent(bidId)}/cancel`,
      );
      return data;
    },
    onSuccess: (_data, variables) => {
      void queryClient.invalidateQueries({ queryKey: ["public-auction", variables.offeringId] });
      void queryClient.invalidateQueries({ queryKey: ["my-auction-bids"] });
      void queryClient.invalidateQueries({ queryKey: ["my-funding-summary"] });
    },
  });
}

export function useReplaceBid() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ offeringId, bidId, ...payload }: ReplaceBidPayload) => {
      const { data } = await api.put<AuctionBidItem>(
        `/offerings/${encodeURIComponent(offeringId)}/auction/bids/${encodeURIComponent(bidId)}`,
        payload,
      );
      return data;
    },
    onSuccess: (_data, variables) => {
      void queryClient.invalidateQueries({ queryKey: ["public-auction", variables.offeringId] });
      void queryClient.invalidateQueries({ queryKey: ["my-auction-bids"] });
      void queryClient.invalidateQueries({ queryKey: ["my-funding-summary"] });
    },
  });
}

export function useCloseAuction(offeringId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const { data } = await api.post<PublicAuction>(`/offerings/${encodeURIComponent(offeringId)}/auction/close`);
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["public-auction", offeringId] });
      void queryClient.invalidateQueries({ queryKey: ["my-auction-bids"] });
      void queryClient.invalidateQueries({ queryKey: ["my-funding-summary"] });
    },
  });
}

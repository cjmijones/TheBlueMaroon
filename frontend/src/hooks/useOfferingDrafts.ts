import axios, { AxiosAdapter, InternalAxiosRequestConfig } from "axios";
import { useEffect, useMemo } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { PublicOfferingDetail, publicOfferingClient } from "./usePublicOfferings";

export type OfferingDraft = {
  id: string;
  creator_id: string;
  status: "draft" | "published";
  version: number;
  title: string;
  description: string;
  content_reference: string | null;
  revenue_share_bps: number | null;
  duration_months: number | null;
  funding_target: string | null;
  funding_maximum: string | null;
  proposed_payment_asset: string | null;
  funding_deadline: string | null;
  expense_policy: string;
  created_at: string;
  updated_at: string;
};

export type DraftChanges = Pick<OfferingDraft, "title" | "description" | "content_reference" | "revenue_share_bps" | "duration_months" | "funding_target" | "funding_maximum" | "proposed_payment_asset" | "funding_deadline" | "expense_policy">;

type DraftList = { items: OfferingDraft[]; total: number };
export type PublicationPolicy = { id: string; version: string; rules: { min_share_bps: number; max_share_bps: number; min_duration_months: number; max_duration_months: number; min_funding_target: string; max_funding_maximum: string; min_deadline_hours: number; max_deadline_hours: number; allowed_payment_labels: string[] } };
type LinkedWallet = { address: string; chain_id: number; is_primary: boolean; ens_name: string | null; linked_at: string };

type SessionHandle = { userId: string; active: boolean; controller: AbortController };

function boundAdapter(token: string, handle: SessionHandle): AxiosAdapter {
  return async (config: InternalAxiosRequestConfig) => {
    if (!handle.active || handle.controller.signal.aborted || config.headers.get("Authorization") !== `Bearer ${token}`) {
      throw new Error("Your session changed. Please retry.");
    }
    return axios.getAdapter(api.defaults.adapter)(config);
  };
}

function useSessionRequests(userId: string, token: string) {
  const handle = useMemo<SessionHandle>(() => ({ userId, active: true, controller: new AbortController() }), [userId]);
  useEffect(() => {
    handle.active = true;
    return () => {
      handle.active = false;
      queueMicrotask(() => { if (!handle.active) handle.controller.abort(); });
    };
  }, [handle]);
  return () => {
    if (handle.userId !== userId || !handle.active || handle.controller.signal.aborted) throw new Error("Your session changed. Please retry.");
    return { headers: { Authorization: `Bearer ${token}` }, signal: handle.controller.signal, adapter: boundAdapter(token, handle) };
  };
}

function checkOwner(draft: OfferingDraft, userId: string) {
  if (draft.creator_id !== userId) throw new Error("Unable to load this draft for the current account.");
  return draft;
}

export function useOfferingDrafts(userId: string, token: string, offset: number) {
  const client = useQueryClient();
  const request = useSessionRequests(userId, token);
  const list = useQuery({
    queryKey: ["offering-drafts", userId, offset],
    queryFn: async () => {
      const { data } = await api.get<DraftList>("/offerings/drafts", { params: { limit: 50, offset }, ...request() });
      data.items.forEach((draft) => checkOwner(draft, userId));
      return data;
    },
  });
  const create = useMutation({
    mutationFn: async (title: string) => {
      const { data } = await api.post<OfferingDraft>("/offerings/drafts", { title }, request());
      return checkOwner(data, userId);
    },
    onSuccess: () => client.invalidateQueries({ queryKey: ["offering-drafts", userId] }),
  });
  return { list, create };
}

export function useOfferingDraft(userId: string, token: string, id: string) {
  const client = useQueryClient();
  const request = useSessionRequests(userId, token);
  const draft = useQuery({
    queryKey: ["offering-draft", userId, id],
    refetchOnMount: "always",
    queryFn: async () => {
      const { data } = await api.get<OfferingDraft>(`/offerings/drafts/${encodeURIComponent(id)}`, request());
      return checkOwner(data, userId);
    },
  });
  const save = useMutation({
    mutationFn: async ({ changes, expectedVersion }: { changes: Partial<DraftChanges>; expectedVersion: number }) => {
      const { data } = await api.patch<OfferingDraft>(`/offerings/drafts/${encodeURIComponent(id)}`, { ...changes, expected_version: expectedVersion }, request());
      return checkOwner(data, userId);
    },
    onSuccess: async (saved) => {
      await client.cancelQueries({ queryKey: ["offering-draft", userId, id], exact: true });
      client.setQueryData(["offering-draft", userId, id], saved);
      await client.invalidateQueries({ queryKey: ["offering-drafts", userId] });
    },
  });
  return { draft, save };
}

export function usePublicationControls(userId: string, token: string, id: string, enabled: boolean) {
  const client = useQueryClient();
  const request = useSessionRequests(userId, token);
  const policy = useQuery({
    queryKey: ["publication-policy", userId], enabled, retry: false,
    queryFn: async () => (await api.get<{ active_policy: PublicationPolicy | null }>("/offerings/publication-policy", request())).data,
  });
  const wallets = useQuery({
    queryKey: ["publication-wallets", userId], enabled, retry: false,
    queryFn: async () => (await api.get<LinkedWallet[]>("/wallets/", request())).data,
  });
  const publish = useMutation({
    mutationFn: async (body: { expected_version: number; wallet_address: string; public_creator_name: string }) => {
      const { data } = await api.post<PublicOfferingDetail>(`/offerings/drafts/${encodeURIComponent(id)}/publish`, body, request());
      if (data.id !== id) throw new Error("The publication response did not match this offering.");
      return data;
    },
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: ["offering-draft", userId, id] }),
        client.invalidateQueries({ queryKey: ["offering-drafts", userId] }),
        publicOfferingClient.invalidateQueries({ queryKey: ["public-offerings"] }),
        publicOfferingClient.invalidateQueries({ queryKey: ["public-offering", id] }),
      ]);
    },
  });
  return { policy, wallets, publish };
}

import { QueryClient, useQuery } from "@tanstack/react-query";

export type PublicOfferingSummary = {
  id: string;
  title: string;
  summary: string;
  public_creator_name: string;
  creator_type: "individual" | "business";
  revenue_share_bps: number;
  duration_months: number;
  funding_target: string;
  funding_maximum: string;
  proposed_payment_asset: string;
  published_at: string;
  funding_status: "not_open";
};
export type PublicOfferingDetail = Omit<PublicOfferingSummary, "summary"> & {
  description: string;
  content_reference: string | null;
  funding_deadline: string;
  expense_policy: string;
  policy_version: string;
  terms_hash: string;
};
type Listing = { items: PublicOfferingSummary[]; total: number };
export const publicOfferingClient = new QueryClient();

function baseUrl() {
  const raw = import.meta.env.VITE_API_DEV_URL?.replace(/\/+$/, "");
  return raw ? (raw.endsWith("/api") ? raw : `${raw}/api`) : "/api";
}

export class PublicOfferingError extends Error {
  constructor(public status: number) { super("Unable to load offering"); }
}

async function publicGet<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(`${baseUrl()}${path}`, { signal, credentials: "omit", cache: "no-store", headers: { Accept: "application/json" } });
  if (!response.ok) throw new PublicOfferingError(response.status);
  return response.json() as Promise<T>;
}

export function usePublicOfferings(offset: number, query: string) {
  const params = new URLSearchParams({ limit: "12", offset: String(offset) });
  if (query) params.set("q", query);
  return useQuery({ queryKey: ["public-offerings", offset, query], queryFn: ({ signal }) => publicGet<Listing>(`/public/offerings?${params.toString()}`, signal), retry: false });
}

export function usePublicOffering(id: string) {
  return useQuery({ queryKey: ["public-offering", id], queryFn: ({ signal }) => publicGet<PublicOfferingDetail>(`/public/offerings/${encodeURIComponent(id)}`, signal), retry: false });
}

export function formatShare(bps: number) {
  return `${Math.floor(bps / 100)}${bps % 100 ? `.${String(bps % 100).padStart(2, "0")}` : ""}%`;
}

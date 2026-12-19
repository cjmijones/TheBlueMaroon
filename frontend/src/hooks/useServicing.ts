import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";

export type MonthlyReportItem = {
  id: string;
  offering_id: string;
  offering_title: string | null;
  period_month: string;
  payment_asset_label: string;
  gross_revenue: string;
  agreed_expenses: string;
  net_profit: string;
  offered_share_bps: number;
  distribution_fee_bps: number;
  holder_pool_gross: string;
  evidence_summary: string;
  evidence_url: string | null;
  status: "reported" | "funded" | "distributed" | "zero_profit";
  entitlement_count: number;
  created_at: string;
  funded_at: string | null;
  distributed_at: string | null;
};

export type EntitlementItem = {
  id: string;
  report_id: string;
  offering_id: string;
  offering_title: string | null;
  period_month: string;
  payment_asset_label: string;
  snapshot_fractions: number;
  gross_entitlement: string;
  distribution_fee: string;
  net_payout: string;
  status: "pending_funding" | "payable" | "held_ineligible" | "paid";
  created_at: string;
  updated_at: string;
};

export type MonthlyReportCreatePayload = {
  period_month: string;
  gross_revenue: string;
  agreed_expenses: string;
  distribution_fee_bps: number;
  evidence_summary: string;
  evidence_url?: string | null;
};

export function useOfferingReports(offeringId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["offering-reports", offeringId],
    enabled,
    queryFn: async () => {
      const { data } = await api.get<{ items: MonthlyReportItem[] }>(
        `/offerings/${encodeURIComponent(offeringId)}/reports`,
      );
      return data.items;
    },
  });
}

export function useSubmitMonthlyReport(offeringId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: MonthlyReportCreatePayload) => {
      const { data } = await api.post<MonthlyReportItem>(
        `/offerings/${encodeURIComponent(offeringId)}/reports`,
        payload,
      );
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["offering-reports", offeringId] });
      void queryClient.invalidateQueries({ queryKey: ["my-entitlements"] });
    },
  });
}

export function useFundDistribution(offeringId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (reportId: string) => {
      const { data } = await api.post<MonthlyReportItem>(
        `/offerings/${encodeURIComponent(offeringId)}/reports/${encodeURIComponent(reportId)}/fund`,
      );
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["offering-reports", offeringId] });
      void queryClient.invalidateQueries({ queryKey: ["my-entitlements"] });
    },
  });
}

export function useMyEntitlements(enabled = true) {
  return useQuery({
    queryKey: ["my-entitlements"],
    enabled,
    queryFn: async () => {
      const { data } = await api.get<{ items: EntitlementItem[] }>("/servicing/my-entitlements");
      return data.items;
    },
  });
}

export function useClaimEntitlement() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (entitlementId: string) => {
      const { data } = await api.post<EntitlementItem>(
        `/servicing/entitlements/${encodeURIComponent(entitlementId)}/claim`,
      );
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["my-entitlements"] });
      void queryClient.invalidateQueries({ queryKey: ["offering-reports"] });
      void queryClient.invalidateQueries({ queryKey: ["my-funding-summary"] });
    },
  });
}

import { FormEvent, useState } from "react";
import { extractApiError } from "../../hooks/useAuctions";
import { useFundDistribution, useOfferingReports, useSubmitMonthlyReport } from "../../hooks/useServicing";

const inputClass = "w-full rounded-lg border border-gray-300 bg-white px-3 py-1.5 text-xs text-gray-900 dark:border-gray-600 dark:bg-gray-800 dark:text-white";
const primaryButton = "w-full rounded-lg bg-blue-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-800 disabled:cursor-not-allowed disabled:opacity-50";
const secondaryButton = "rounded-lg border border-gray-300 px-2.5 py-1 text-xs font-medium text-gray-700 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50 dark:border-gray-600 dark:text-gray-200 dark:hover:bg-gray-800";

export default function MonthlyReportsPanel({
  offeringId,
  assetLabel,
  isCreatorOrAdmin = false,
}: {
  offeringId: string;
  assetLabel: string;
  isCreatorOrAdmin?: boolean;
}) {
  const reports = useOfferingReports(offeringId, true);
  const submitReport = useSubmitMonthlyReport(offeringId);
  const fundDistribution = useFundDistribution(offeringId);

  const now = new Date();
  const defaultPeriod = `${now.getUTCFullYear()}-${String(now.getUTCMonth() + 1).padStart(2, "0")}`;
  const [periodMonth, setPeriodMonth] = useState(defaultPeriod);
  const [grossRevenue, setGrossRevenue] = useState("");
  const [agreedExpenses, setAgreedExpenses] = useState("0");
  const [feeBps, setFeeBps] = useState("200");
  const [evidenceSummary, setEvidenceSummary] = useState("");
  const [evidenceUrl, setEvidenceUrl] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setErrorMsg(null);
    setNotice(null);
    try {
      await submitReport.mutateAsync({
        period_month: periodMonth.trim(),
        gross_revenue: grossRevenue.trim(),
        agreed_expenses: agreedExpenses.trim(),
        distribution_fee_bps: Number(feeBps),
        evidence_summary: evidenceSummary.trim(),
        evidence_url: evidenceUrl.trim() || null,
      });
      setGrossRevenue("");
      setAgreedExpenses("0");
      setEvidenceSummary("");
      setEvidenceUrl("");
      setNotice("Monthly profit report recorded.");
    } catch (error) {
      setErrorMsg(extractApiError(error, "Could not submit monthly report."));
    }
  };

  const onFund = async (reportId: string) => {
    setErrorMsg(null);
    setNotice(null);
    try {
      await fundDistribution.mutateAsync(reportId);
      setNotice("Distribution funded. Eligible holders can now claim payouts.");
    } catch (error) {
      setErrorMsg(extractApiError(error, "Could not fund distribution."));
    }
  };

  return (
    <div className="space-y-3 border-t border-gray-200 pt-3 dark:border-gray-700">
      <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">Monthly profit reports</p>
      {reports.isLoading ? (
        <p className="text-xs text-gray-500">Loading reports...</p>
      ) : (reports.data?.length ?? 0) === 0 ? (
        <p className="text-xs text-gray-500">No monthly reports submitted yet.</p>
      ) : (
        <div className="space-y-2">
          {reports.data!.map((report) => (
            <div key={report.id} className="rounded-lg border border-gray-200 p-2.5 text-xs dark:border-gray-700">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold">{report.period_month}</span>
                <span className="rounded bg-gray-100 px-1.5 py-0.5 text-[11px] dark:bg-gray-800">
                  {report.status.replace("_", " ")}
                </span>
              </div>
              <p className="mt-1 text-gray-600 dark:text-gray-300">
                Net profit: {report.net_profit} {assetLabel} - Holder pool: {report.holder_pool_gross} {assetLabel}
              </p>
              <p className="mt-1 text-gray-500">{report.evidence_summary}</p>
              {isCreatorOrAdmin && report.status === "reported" && (
                <button
                  type="button"
                  disabled={fundDistribution.isPending}
                  onClick={() => void onFund(report.id)}
                  className={`${secondaryButton} mt-2`}
                >
                  {fundDistribution.isPending ? "Funding..." : "Creator / Admin: fund distribution"}
                </button>
              )}
            </div>
          ))}
        </div>
      )}

      {isCreatorOrAdmin && (
        <details className="rounded-lg border border-gray-200 p-2.5 text-xs dark:border-gray-700">
          <summary className="cursor-pointer font-medium text-blue-700 dark:text-blue-300">
            Creator / Admin: submit monthly report
          </summary>
          <form onSubmit={onSubmit} className="mt-2.5 space-y-2">
            <label className="block">
              <span className="text-gray-500">Month (YYYY-MM)</span>
              <input type="text" required pattern="[0-9]{4}-(0[1-9]|1[0-2])" value={periodMonth} onChange={(e) => setPeriodMonth(e.target.value)} className={inputClass} />
            </label>
            <label className="block">
              <span className="text-gray-500">Gross revenue ({assetLabel})</span>
              <input type="text" inputMode="decimal" required value={grossRevenue} onChange={(e) => setGrossRevenue(e.target.value)} placeholder="e.g. 5000" className={inputClass} />
            </label>
            <label className="block">
              <span className="text-gray-500">Agreed expenses ({assetLabel})</span>
              <input type="text" inputMode="decimal" required value={agreedExpenses} onChange={(e) => setAgreedExpenses(e.target.value)} className={inputClass} />
            </label>
            <label className="block">
              <span className="text-gray-500">Distribution fee (bps, 200 = 2%)</span>
              <input type="number" min={0} max={10000} required value={feeBps} onChange={(e) => setFeeBps(e.target.value)} className={inputClass} />
            </label>
            <label className="block">
              <span className="text-gray-500">Revenue and expense evidence summary</span>
              <textarea required rows={2} value={evidenceSummary} onChange={(e) => setEvidenceSummary(e.target.value)} className={inputClass} />
            </label>
            <label className="block">
              <span className="text-gray-500">Evidence link (optional https URL)</span>
              <input type="url" value={evidenceUrl} onChange={(e) => setEvidenceUrl(e.target.value)} placeholder="https://..." className={inputClass} />
            </label>
            <button type="submit" disabled={submitReport.isPending} className={primaryButton}>
              {submitReport.isPending ? "Submitting..." : "Submit monthly report"}
            </button>
          </form>
        </details>
      )}

      {errorMsg && <p role="alert" className="text-xs text-red-600 dark:text-red-400">{errorMsg}</p>}
      {notice && <p role="status" className="text-xs text-green-700 dark:text-green-400">{notice}</p>}
    </div>
  );
}

import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";

import { ApiError, apiGet } from "../lib/api";

type JournalLeg = {
  account_id: string;
  asset_id: string;
  decimals: number;
  units: string;
  amount: string;
};

type AdminJournalItem = {
  id: string;
  event_key: string;
  event_type: string;
  reference: string;
  sealed: boolean;
  is_balanced: boolean;
  created_at: string | null;
  entries: JournalLeg[];
};

type JournalsResponse = {
  items: AdminJournalItem[];
  limit: number;
  offset: number;
};

export default function JournalLedgerPanel({ accessToken }: { accessToken: string }) {
  const [items, setItems] = useState<AdminJournalItem[]>([]);
  const [eventType, setEventType] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (selectedType: string) => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({ limit: "20", offset: "0" });
      if (selectedType) params.set("event_type", selectedType);
      const data = await apiGet<JournalsResponse>(`/api/admin/journals?${params.toString()}`, accessToken);
      setItems(data.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load journal ledger");
    } finally {
      setLoading(false);
    }
  }, [accessToken]);

  useEffect(() => {
    void load(eventType);
  }, [eventType, load]);

  return (
    <section className="workspace">
      <div className="section-heading">
        <div>
          <h2>Financial Journal & Reconciliation</h2>
          <p>Immutable double-entry ledger covering bid holds, cancellations, auction settlement, distribution funding, and holder claims.</p>
        </div>
        <div className="header-actions">
          <select
            aria-label="Filter journal event type"
            value={eventType}
            onChange={(event) => setEventType(event.target.value)}
            className="icon-button"
          >
            <option value="">All events</option>
            <option value="auction_bid_hold">Bid holds</option>
            <option value="auction_bid_cancel">Bid cancels</option>
            <option value="auction_close_funded">Auction funded</option>
            <option value="auction_close_failed">Auction failed</option>
            <option value="monthly_distribution_funded">Distribution funded</option>
            <option value="monthly_distribution_payout">Holder payout</option>
          </select>
          <button className="icon-button" type="button" disabled={loading} onClick={() => void load(eventType)}>
            <RefreshCw size={16} aria-hidden="true" />
            Refresh
          </button>
        </div>
      </div>

      {error ? <div className="error-banner">{error}</div> : null}

      <div className="table-shell">
        <table>
          <thead>
            <tr>
              <th>Event</th>
              <th>Reference</th>
              <th>Balanced</th>
              <th>Entries</th>
              <th>Recorded</th>
            </tr>
          </thead>
          <tbody>
            {items.map((journal) => (
              <tr key={journal.id}>
                <td>
                  <div className="user-cell">
                    <strong>{journal.event_type}</strong>
                    <span className="cell-note">{journal.event_key}</span>
                  </div>
                </td>
                <td>{journal.reference}</td>
                <td>
                  <span className={`status-badge status-${journal.is_balanced ? "clear" : "reject"}`}>
                    {journal.is_balanced ? "balanced" : "imbalanced"}
                  </span>
                </td>
                <td>
                  <div className="user-cell">
                    {journal.entries.map((leg) => (
                      <span key={`${journal.id}-${leg.account_id}`}>
                        {leg.account_id}: {leg.amount}
                      </span>
                    ))}
                  </div>
                </td>
                <td>{journal.created_at ? new Date(journal.created_at).toLocaleString() : "Not recorded"}</td>
              </tr>
            ))}
            {!loading && items.length === 0 ? (
              <tr>
                <td colSpan={5}>
                  <div className="empty-state">No financial journal records yet.</div>
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
        {loading ? <div className="table-loading">Loading journals...</div> : null}
      </div>
    </section>
  );
}

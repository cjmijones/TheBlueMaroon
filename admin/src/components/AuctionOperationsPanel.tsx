import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";

import { ApiError, apiGet, apiPost } from "../lib/api";

type OfferingOperationItem = {
  offering_id: string;
  title: string;
  public_creator_name: string;
  creator_id: string;
  payment_asset_label: string;
  funding_target: string | null;
  funding_maximum: string | null;
  published_at: string | null;
  auction_status: "not_open" | "open" | "closed_funded" | "closed_failed";
  fraction_supply: number | null;
  active_bid_count: number;
  total_active_quantity: number;
  total_active_secured: string | null;
  gross_accepted: string | null;
  platform_fee: string | null;
  creator_net_proceeds: string | null;
  monthly_report_count: number;
  held_ineligible_entitlements: number;
};

type OperationsResponse = {
  items: OfferingOperationItem[];
  limit: number;
  offset: number;
};

export default function AuctionOperationsPanel({ accessToken }: { accessToken: string }) {
  const [items, setItems] = useState<OfferingOperationItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiGet<OperationsResponse>("/api/admin/offerings/operations?limit=25&offset=0", accessToken);
      setItems(data.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load offering operations");
    } finally {
      setLoading(false);
    }
  }, [accessToken]);

  useEffect(() => {
    void load();
  }, [load]);

  const openAuction = async (offeringId: string) => {
    setBusyId(offeringId);
    setError(null);
    setNotice(null);
    try {
      await apiPost(`/api/offerings/${encodeURIComponent(offeringId)}/auction`, accessToken, {
        fraction_supply: 1000,
        payment_decimals: 6,
        funding_fee_bps: 250,
      });
      setNotice("Auction opened with 1,000 fractions and 2.5% funding fee.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to open auction");
    } finally {
      setBusyId(null);
    }
  };

  const closeAuction = async (offeringId: string) => {
    setBusyId(offeringId);
    setError(null);
    setNotice(null);
    try {
      await apiPost(`/api/offerings/${encodeURIComponent(offeringId)}/auction/close`, accessToken);
      setNotice("Auction closed and allocations/refunds recorded.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to close auction");
    } finally {
      setBusyId(null);
    }
  };

  return (
    <section className="workspace">
      <div className="section-heading">
        <div>
          <h2>Offerings, Auctions & Servicing</h2>
          <p>Monitor published offerings, open or close pay-as-bid auctions, and track monthly report counts and held payouts.</p>
        </div>
        <button className="icon-button" type="button" disabled={loading} onClick={() => void load()}>
          <RefreshCw size={16} aria-hidden="true" />
          Refresh
        </button>
      </div>

      {error ? <div className="error-banner">{error}</div> : null}
      {notice ? <div className="notice">{notice}</div> : null}

      <div className="table-shell">
        <table>
          <thead>
            <tr>
              <th>Offering</th>
              <th>Status</th>
              <th>Target / Max</th>
              <th>Bids / Proceeds</th>
              <th>Servicing</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.offering_id}>
                <td>
                  <div className="user-cell">
                    <strong>{item.title}</strong>
                    <span>{item.public_creator_name}</span>
                  </div>
                </td>
                <td>
                  <span className={`status-badge status-${item.auction_status === "closed_funded" ? "clear" : item.auction_status === "open" ? "pending" : "not_started"}`}>
                    {item.auction_status.replace("_", " ")}
                  </span>
                </td>
                <td>
                  <span>{item.funding_target ?? "-"} / {item.funding_maximum ?? "-"} {item.payment_asset_label}</span>
                </td>
                <td>
                  {item.auction_status === "open" ? (
                    <div className="user-cell">
                      <strong>{item.active_bid_count} active bids</strong>
                      <span>{item.total_active_quantity} fr. ({item.total_active_secured ?? "0"} {item.payment_asset_label})</span>
                    </div>
                  ) : item.auction_status === "closed_funded" ? (
                    <div className="user-cell">
                      <strong>Gross {item.gross_accepted ?? "0"} {item.payment_asset_label}</strong>
                      <span>Fee {item.platform_fee ?? "0"} / Net {item.creator_net_proceeds ?? "0"}</span>
                    </div>
                  ) : (
                    <span className="muted">No active auction</span>
                  )}
                </td>
                <td>
                  <div className="user-cell">
                    <strong>{item.monthly_report_count} reports</strong>
                    <span>{item.held_ineligible_entitlements} held payouts</span>
                  </div>
                </td>
                <td>
                  {item.auction_status === "not_open" ? (
                    <button
                      className="primary-button compact"
                      type="button"
                      disabled={busyId === item.offering_id}
                      onClick={() => void openAuction(item.offering_id)}
                    >
                      {busyId === item.offering_id ? "Opening..." : "Open auction"}
                    </button>
                  ) : item.auction_status === "open" ? (
                    <button
                      className="icon-button"
                      type="button"
                      disabled={busyId === item.offering_id}
                      onClick={() => void closeAuction(item.offering_id)}
                    >
                      {busyId === item.offering_id ? "Closing..." : "Close & allocate"}
                    </button>
                  ) : (
                    <span className="muted">Settled</span>
                  )}
                </td>
              </tr>
            ))}
            {!loading && items.length === 0 ? (
              <tr>
                <td colSpan={6}>
                  <div className="empty-state">No published offerings yet.</div>
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
        {loading ? <div className="table-loading">Loading offerings...</div> : null}
      </div>
    </section>
  );
}

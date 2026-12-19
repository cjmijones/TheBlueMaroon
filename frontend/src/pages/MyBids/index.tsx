import { FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import PageMeta from "../../components/common/PageMeta";
import {
  AuctionBidItem,
  extractApiError,
  useCancelBid,
  useMyBids,
  useMyFundingSummary,
  useReplaceBid,
} from "../../hooks/useAuctions";
import { useClaimEntitlement, useMyEntitlements } from "../../hooks/useServicing";

const panel = "rounded-xl border border-gray-200 bg-white p-5 dark:border-gray-700 dark:bg-gray-900";
const secondary = "rounded-lg border border-gray-300 px-3 py-1.5 text-xs font-medium text-gray-700 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50 dark:border-gray-600 dark:text-gray-200 dark:hover:bg-gray-800";
const inputClass = "rounded-lg border border-gray-300 bg-white px-2.5 py-1.5 text-xs text-gray-900 dark:border-gray-600 dark:bg-gray-800 dark:text-white";

function badgeClass(status: string) {
  if (status === "allocated" || status === "paid") return "bg-green-100 text-green-800 dark:bg-green-900/40 dark:text-green-200";
  if (status === "active" || status === "payable") return "bg-blue-100 text-blue-800 dark:bg-blue-900/40 dark:text-blue-200";
  if (status === "refund_due" || status === "held_ineligible") return "bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-200";
  return "bg-gray-100 text-gray-700 dark:bg-gray-800 dark:text-gray-300";
}

export default function MyBidsPage() {
  const bids = useMyBids();
  const summary = useMyFundingSummary();
  const entitlements = useMyEntitlements();
  const cancelBid = useCancelBid();
  const replaceBid = useReplaceBid();
  const claimEntitlement = useClaimEntitlement();
  const [editingBidId, setEditingBidId] = useState<string | null>(null);
  const [editQuantity, setEditQuantity] = useState("");
  const [editUnitPrice, setEditUnitPrice] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [noticeMsg, setNoticeMsg] = useState<string | null>(null);

  const startEdit = (bid: AuctionBidItem) => {
    setErrorMsg(null);
    setNoticeMsg(null);
    setEditingBidId(bid.id);
    setEditQuantity(String(bid.quantity));
    setEditUnitPrice(bid.unit_price);
  };

  const onReplace = async (event: FormEvent, bid: AuctionBidItem) => {
    event.preventDefault();
    setErrorMsg(null);
    setNoticeMsg(null);
    const qty = Number(editQuantity);
    if (!Number.isInteger(qty) || qty < 1) {
      setErrorMsg("Enter a whole-number quantity of at least 1.");
      return;
    }
    try {
      await replaceBid.mutateAsync({
        offeringId: bid.offering_id,
        bidId: bid.id,
        quantity: qty,
        unit_price: editUnitPrice.trim(),
      });
      setEditingBidId(null);
      setNoticeMsg("Bid replaced atomically with a new priority and hold.");
    } catch (error) {
      setErrorMsg(extractApiError(error, "Could not replace bid."));
    }
  };

  const onCancel = async (offeringId: string, bidId: string) => {
    setErrorMsg(null);
    setNoticeMsg(null);
    try {
      await cancelBid.mutateAsync({ offeringId, bidId });
      setNoticeMsg("Bid cancelled and refund obligation recorded.");
    } catch (error) {
      setErrorMsg(extractApiError(error, "Could not cancel bid."));
    }
  };

  const onClaim = async (entitlementId: string) => {
    setErrorMsg(null);
    setNoticeMsg(null);
    try {
      await claimEntitlement.mutateAsync(entitlementId);
      setNoticeMsg("Payout claimed and recorded in the financial journal.");
    } catch (error) {
      setErrorMsg(extractApiError(error, "Could not claim payout."));
    }
  };

  return (
    <div className="space-y-6">
      <PageMeta title="My bids and allocations | TheBlueMaroon" description="Track active auction bids, allocated fractions, and refunds due." />
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-gray-900 dark:text-white">My bids and allocations</h1>
          <p className="mt-1 text-sm text-gray-600 dark:text-gray-400">
            Track active pay-as-bid holds, allocated fractions, and refunds due across offerings.
          </p>
        </div>
        <Link to="/explore" className="text-sm font-medium text-blue-700 underline dark:text-blue-300">
          Browse offerings
        </Link>
      </div>

      {errorMsg && <div role="alert" className={`${panel} text-sm text-red-700 dark:text-red-300`}>{errorMsg}</div>}
      {noticeMsg && <div role="status" className={`${panel} text-sm text-green-700 dark:text-green-300`}>{noticeMsg}</div>}

      {(summary.data?.length ?? 0) > 0 && (
        <section className="space-y-3">
          {summary.data!.map((item) => (
            <div key={item.payment_asset_label} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              <div className={panel}>
                <p className="text-xs uppercase text-gray-500">Active held ({item.payment_asset_label})</p>
                <p className="mt-1 text-lg font-semibold text-gray-900 dark:text-white">{item.active_held}</p>
              </div>
              <div className={panel}>
                <p className="text-xs uppercase text-gray-500">Allocated ({item.allocated_fractions} fr.)</p>
                <p className="mt-1 text-lg font-semibold text-gray-900 dark:text-white">{item.allocated_principal} {item.payment_asset_label}</p>
              </div>
              <div className={panel}>
                <p className="text-xs uppercase text-gray-500">Refunds due</p>
                <p className="mt-1 text-lg font-semibold text-gray-900 dark:text-white">{item.refund_due} {item.payment_asset_label}</p>
              </div>
              <div className={panel}>
                <p className="text-xs uppercase text-gray-500">Claimable payouts</p>
                <p className="mt-1 text-lg font-semibold text-blue-700 dark:text-blue-300">{item.claimable_payouts} {item.payment_asset_label}</p>
              </div>
              <div className={panel}>
                <p className="text-xs uppercase text-gray-500">Paid distributions</p>
                <p className="mt-1 text-lg font-semibold text-green-700 dark:text-green-400">{item.claimed_payouts} {item.payment_asset_label}</p>
              </div>
            </div>
          ))}
        </section>
      )}

      {bids.isLoading ? (
        <p className="text-sm text-gray-500">Loading bids...</p>
      ) : bids.isError ? (
        <div role="alert" className={panel}>
          <p className="text-sm">Could not load your bids.</p>
          <button type="button" onClick={() => void bids.refetch()} className={`${secondary} mt-3`}>Retry</button>
        </div>
      ) : (bids.data?.length ?? 0) === 0 ? (
        <div className={panel}>
          <h2 className="font-semibold text-gray-900 dark:text-white">No bids yet</h2>
          <p className="mt-1 text-sm text-gray-600 dark:text-gray-400">
            Open an offering with an active auction from Explore to place your first bid.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {bids.data!.map((bid) => (
            <article key={bid.id} className={`${panel} space-y-3`}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <Link
                    to={`/offerings/${encodeURIComponent(bid.offering_id)}`}
                    className="text-base font-semibold text-gray-900 hover:underline dark:text-white"
                  >
                    {bid.offering_title || `Offering ${bid.offering_id.slice(0, 8)}`}
                  </Link>
                  <p className="text-xs text-gray-500">
                    Priority #{bid.priority} - Wallet {bid.wallet_address.slice(0, 8)}...{bid.wallet_address.slice(-6)}
                  </p>
                </div>
                <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${badgeClass(bid.status)}`}>
                  {bid.status.replace("_", " ")}
                </span>
              </div>

              <dl className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
                <div>
                  <dt className="text-xs text-gray-500">Requested / unit price</dt>
                  <dd className="font-medium">{bid.quantity} @ {bid.unit_price} {bid.payment_asset_label}</dd>
                </div>
                <div>
                  <dt className="text-xs text-gray-500">Secured hold</dt>
                  <dd className="font-medium">{bid.secured_funds} {bid.payment_asset_label}</dd>
                </div>
                <div>
                  <dt className="text-xs text-gray-500">Allocated / accepted</dt>
                  <dd className="font-medium">
                    {bid.allocated_quantity !== null
                      ? `${bid.allocated_quantity} fractions (${bid.accepted_principal ?? "0"} ${bid.payment_asset_label})`
                      : "Pending close"}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-gray-500">Refund due</dt>
                  <dd className="font-medium">
                    {bid.refund_due !== null ? `${bid.refund_due} ${bid.payment_asset_label}` : "Pending close"}
                  </dd>
                </div>
              </dl>

              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-gray-100 pt-2 text-xs text-gray-500 dark:border-gray-800">
                <span>
                  Auction: {bid.auction_status.replace("_", " ")} - {bid.tokens_locked ? "Funding lock active" : "Funding lock cleared"}
                </span>
                {bid.status === "active" && bid.auction_status === "open" && (
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={replaceBid.isPending || cancelBid.isPending}
                      onClick={() => (editingBidId === bid.id ? setEditingBidId(null) : startEdit(bid))}
                      className={secondary}
                    >
                      {editingBidId === bid.id ? "Close editor" : "Replace bid"}
                    </button>
                    <button
                      type="button"
                      disabled={cancelBid.isPending || replaceBid.isPending}
                      onClick={() => void onCancel(bid.offering_id, bid.id)}
                      className={secondary}
                    >
                      {cancelBid.isPending ? "Cancelling..." : "Cancel bid"}
                    </button>
                  </div>
                )}
              </div>

              {editingBidId === bid.id && bid.status === "active" && bid.auction_status === "open" && (
                <form
                  onSubmit={(event) => void onReplace(event, bid)}
                  className="flex flex-wrap items-end gap-3 rounded-lg border border-gray-200 bg-gray-50 p-3 text-xs dark:border-gray-700 dark:bg-gray-800/50"
                >
                  <label className="flex flex-col gap-1">
                    <span className="text-gray-500">New quantity</span>
                    <input
                      type="number"
                      min={1}
                      required
                      value={editQuantity}
                      onChange={(e) => setEditQuantity(e.target.value)}
                      className={inputClass}
                    />
                  </label>
                  <label className="flex flex-col gap-1">
                    <span className="text-gray-500">New unit price ({bid.payment_asset_label})</span>
                    <input
                      type="text"
                      inputMode="decimal"
                      required
                      value={editUnitPrice}
                      onChange={(e) => setEditUnitPrice(e.target.value)}
                      className={inputClass}
                    />
                  </label>
                  <button
                    type="submit"
                    disabled={replaceBid.isPending}
                    className="rounded-lg bg-blue-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-800 disabled:opacity-50"
                  >
                    {replaceBid.isPending ? "Replacing..." : "Confirm replacement"}
                  </button>
                  <span className="text-[11px] text-gray-500">
                    Replaces this bid atomically and assigns a new queue priority.
                  </span>
                </form>
              )}
            </article>
          ))}
        </div>
      )}

      <section className="space-y-4 pt-2">
        <div>
          <h2 className="text-xl font-semibold text-gray-900 dark:text-white">Monthly profit distributions</h2>
          <p className="mt-1 text-sm text-gray-600 dark:text-gray-400">
            Holder entitlements from funded creator monthly reports. Held payouts remain preserved until eligibility is restored.
          </p>
        </div>
        {entitlements.isLoading ? (
          <p className="text-sm text-gray-500">Loading distributions...</p>
        ) : (entitlements.data?.length ?? 0) === 0 ? (
          <div className={panel}>
            <p className="text-sm text-gray-600 dark:text-gray-400">No monthly profit distributions recorded yet.</p>
          </div>
        ) : (
          <div className="space-y-3">
            {entitlements.data!.map((ent) => (
              <article key={ent.id} className={`${panel} space-y-3`}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <Link
                      to={`/offerings/${encodeURIComponent(ent.offering_id)}`}
                      className="text-base font-semibold text-gray-900 hover:underline dark:text-white"
                    >
                      {ent.offering_title || `Offering ${ent.offering_id.slice(0, 8)}`}
                    </Link>
                    <p className="text-xs text-gray-500">
                      Period {ent.period_month} - Snapshot {ent.snapshot_fractions} fractions
                    </p>
                  </div>
                  <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${badgeClass(ent.status)}`}>
                    {ent.status.replace("_", " ")}
                  </span>
                </div>
                <dl className="grid gap-3 text-sm sm:grid-cols-3">
                  <div>
                    <dt className="text-xs text-gray-500">Gross entitlement</dt>
                    <dd className="font-medium">{ent.gross_entitlement} {ent.payment_asset_label}</dd>
                  </div>
                  <div>
                    <dt className="text-xs text-gray-500">Distribution fee</dt>
                    <dd className="font-medium">{ent.distribution_fee} {ent.payment_asset_label}</dd>
                  </div>
                  <div>
                    <dt className="text-xs text-gray-500">Net payout</dt>
                    <dd className="font-medium">{ent.net_payout} {ent.payment_asset_label}</dd>
                  </div>
                </dl>
                {(ent.status === "payable" || ent.status === "held_ineligible") && (
                  <div className="flex items-center justify-between border-t border-gray-100 pt-2 text-xs text-gray-500 dark:border-gray-800">
                    <span>
                      {ent.status === "held_ineligible"
                        ? "Held due to KYC or wallet eligibility — claim once restored."
                        : "Ready to claim."}
                    </span>
                    <button
                      type="button"
                      disabled={claimEntitlement.isPending}
                      onClick={() => void onClaim(ent.id)}
                      className={secondary}
                    >
                      {claimEntitlement.isPending ? "Claiming..." : "Claim payout"}
                    </button>
                  </div>
                )}
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

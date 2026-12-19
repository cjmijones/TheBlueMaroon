import { useState } from "react";
import { Link } from "react-router-dom";
import PageMeta from "../../components/common/PageMeta";
import { extractApiError, useCancelBid, useMyBids } from "../../hooks/useAuctions";

const panel = "rounded-xl border border-gray-200 bg-white p-5 dark:border-gray-700 dark:bg-gray-900";
const secondary = "rounded-lg border border-gray-300 px-3 py-1.5 text-xs font-medium text-gray-700 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50 dark:border-gray-600 dark:text-gray-200 dark:hover:bg-gray-800";

function badgeClass(status: string) {
  if (status === "allocated") return "bg-green-100 text-green-800 dark:bg-green-900/40 dark:text-green-200";
  if (status === "active") return "bg-blue-100 text-blue-800 dark:bg-blue-900/40 dark:text-blue-200";
  if (status === "refund_due") return "bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-200";
  return "bg-gray-100 text-gray-700 dark:bg-gray-800 dark:text-gray-300";
}

export default function MyBidsPage() {
  const bids = useMyBids();
  const cancelBid = useCancelBid();
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const onCancel = async (offeringId: string, bidId: string) => {
    setErrorMsg(null);
    try {
      await cancelBid.mutateAsync({ offeringId, bidId });
    } catch (error) {
      setErrorMsg(extractApiError(error, "Could not cancel bid."));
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
                  <button
                    type="button"
                    disabled={cancelBid.isPending}
                    onClick={() => void onCancel(bid.offering_id, bid.id)}
                    className={secondary}
                  >
                    {cancelBid.isPending ? "Cancelling..." : "Cancel bid"}
                  </button>
                )}
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}

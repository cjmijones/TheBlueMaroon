import { FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { useSupabaseAuth } from "../../providers/SupabaseAuthProvider";
import { useUserProfile } from "../../hooks/userProfile";
import MonthlyReportsPanel from "./MonthlyReportsPanel";
import {
  extractApiError,
  useCloseAuction,
  useLinkedWallets,
  useOpenAuction,
  usePlaceBid,
  usePublicAuction,
} from "../../hooks/useAuctions";

const inputClass = "w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm text-gray-900 dark:border-gray-600 dark:bg-gray-800 dark:text-white";
const primaryButton = "w-full rounded-lg bg-blue-700 px-4 py-2 text-sm font-medium text-white hover:bg-blue-800 disabled:cursor-not-allowed disabled:opacity-50";
const secondaryButton = "w-full rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50 dark:border-gray-600 dark:text-gray-200 dark:hover:bg-gray-800";

export default function AuctionFundingPanel({
  offeringId,
  termsHash,
  paymentAssetLabel,
}: {
  offeringId: string;
  termsHash: string;
  paymentAssetLabel: string;
}) {
  const { isAuthenticated, user } = useSupabaseAuth();
  const profile = useUserProfile();
  const auctionQuery = usePublicAuction(offeringId);
  const walletsQuery = useLinkedWallets(user?.id, isAuthenticated);
  const openAuction = useOpenAuction(offeringId);
  const placeBid = usePlaceBid(offeringId);
  const closeAuction = useCloseAuction(offeringId);

  const isCreatorOrAdmin = Boolean(
    profile?.roles?.includes("admin")
    || profile?.roles?.includes("creator")
    || profile?.capabilities?.can_create_asset,
  );
  const kycClear = profile?.verification?.kyc_status === "clear";

  const [supply, setSupply] = useState("1000");
  const [feeBps, setFeeBps] = useState("250");
  const [quantity, setQuantity] = useState("1");
  const [unitPrice, setUnitPrice] = useState("");
  const [selectedWallet, setSelectedWallet] = useState("");
  const [termsAccepted, setTermsAccepted] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const auction = auctionQuery.data;
  const status = auction?.status ?? "not_open";
  const wallets = walletsQuery.data ?? [];
  const effectiveWallet = selectedWallet || wallets.find((w) => w.is_primary)?.address || wallets[0]?.address || "";
  const assetLabel = auction?.payment_asset_label ?? paymentAssetLabel;

  const parsedQty = Number(quantity);
  const parsedPrice = Number(unitPrice);
  const estimatedTotal = Number.isFinite(parsedQty) && parsedQty > 0 && Number.isFinite(parsedPrice) && parsedPrice > 0
    ? (parsedQty * parsedPrice).toLocaleString(undefined, { maximumFractionDigits: 6 })
    : null;

  const handleOpen = async (event: FormEvent) => {
    event.preventDefault();
    setErrorMsg(null);
    setFeedback(null);
    try {
      await openAuction.mutateAsync({
        fraction_supply: Number(supply),
        payment_decimals: 6,
        funding_fee_bps: Number(feeBps),
      });
      setFeedback("Auction opened for funding.");
    } catch (error) {
      setErrorMsg(extractApiError(error, "Could not open auction."));
    }
  };

  const handleBid = async (event: FormEvent) => {
    event.preventDefault();
    setErrorMsg(null);
    setFeedback(null);
    if (!effectiveWallet) {
      setErrorMsg("Link a wallet in your Web3 Dashboard before bidding.");
      return;
    }
    if (!termsAccepted) {
      setErrorMsg("Confirm acceptance of the published offering terms before placing a bid.");
      return;
    }
    try {
      await placeBid.mutateAsync({
        quantity: Number(quantity),
        unit_price: unitPrice.trim(),
        wallet_address: effectiveWallet,
        accepted_terms_hash: termsHash,
      });
      setUnitPrice("");
      setTermsAccepted(false);
      setFeedback("Bid placed with a verified funding hold. Track it in My bids.");
    } catch (error) {
      setErrorMsg(extractApiError(error, "Could not place bid."));
    }
  };

  const handleClose = async () => {
    setErrorMsg(null);
    setFeedback(null);
    try {
      const closed = await closeAuction.mutateAsync();
      setFeedback(
        closed.status === "closed_funded"
          ? "Auction closed: funding target met and allocations recorded."
          : "Auction closed: target missed and refunds recorded.",
      );
    } catch (error) {
      setErrorMsg(extractApiError(error, "Could not close auction."));
    }
  };

  if (auctionQuery.isError) {
    return (
      <div role="alert" className="space-y-2 border-t border-gray-200 pt-3 text-xs dark:border-gray-700">
        <p className="text-red-600 dark:text-red-400">Could not load auction status.</p>
        <button type="button" onClick={() => void auctionQuery.refetch()} className={secondaryButton}>
          Retry
        </button>
      </div>
    );
  }

  if (status === "not_open") {
    return (
      <div className="space-y-3 border-t border-gray-200 pt-3 dark:border-gray-700">
        <p className="text-sm font-medium">Funding is not open.</p>
        {isAuthenticated && isCreatorOrAdmin && (
          <details className="rounded-lg border border-gray-200 p-3 text-sm dark:border-gray-700">
            <summary className="cursor-pointer font-medium text-blue-700 dark:text-blue-300">
              Creator / Admin: open auction
            </summary>
            <form onSubmit={handleOpen} className="mt-3 space-y-2">
              <label className="block">
                <span className="text-xs text-gray-500">Fraction supply</span>
                <input
                  type="number"
                  min={1}
                  required
                  value={supply}
                  onChange={(e) => setSupply(e.target.value)}
                  className={inputClass}
                />
              </label>
              <label className="block">
                <span className="text-xs text-gray-500">Funding fee (bps, 250 = 2.5%)</span>
                <input
                  type="number"
                  min={0}
                  max={10000}
                  required
                  value={feeBps}
                  onChange={(e) => setFeeBps(e.target.value)}
                  className={inputClass}
                />
              </label>
              <button type="submit" disabled={openAuction.isPending} className={primaryButton}>
                {openAuction.isPending ? "Opening..." : "Open auction"}
              </button>
            </form>
          </details>
        )}
        {errorMsg && <p role="alert" className="text-xs text-red-600 dark:text-red-400">{errorMsg}</p>}
        {feedback && <p role="status" className="text-xs text-green-700 dark:text-green-400">{feedback}</p>}
      </div>
    );
  }

  if (status === "open") {
    return (
      <div className="space-y-3 border-t border-gray-200 pt-3 dark:border-gray-700">
        <p className="text-sm font-semibold text-green-700 dark:text-green-400">Pay-as-bid auction open</p>
        <dl className="space-y-1 text-xs">
          <div className="flex justify-between"><dt className="text-gray-500">Fraction supply</dt><dd>{auction?.fraction_supply?.toLocaleString()}</dd></div>
          <div className="flex justify-between"><dt className="text-gray-500">Active bids</dt><dd>{auction?.active_bid_count ?? 0}</dd></div>
          <div className="flex justify-between"><dt className="text-gray-500">Active demand</dt><dd>{auction?.total_active_quantity ?? 0} fractions</dd></div>
          <div className="flex justify-between"><dt className="text-gray-500">Secured bids</dt><dd>{auction?.total_active_secured ?? "0"} {assetLabel}</dd></div>
        </dl>

        {isAuthenticated ? (
          <>
            {profile && !kycClear && (
              <p className="rounded-lg bg-amber-50 p-2.5 text-xs text-amber-800 dark:bg-amber-900/30 dark:text-amber-200">
                Identity verification (KYC) is required before bidding.{" "}
                <Link to="/web3-commerce" className="font-medium underline">Complete KYC & wallet setup</Link>
              </p>
            )}
            <form onSubmit={handleBid} className="space-y-2">
              <label className="block">
                <span className="text-xs text-gray-500">Quantity (fractions)</span>
                <input
                  type="number"
                  min={1}
                  required
                  value={quantity}
                  onChange={(e) => setQuantity(e.target.value)}
                  className={inputClass}
                />
              </label>
              <label className="block">
                <span className="text-xs text-gray-500">Unit price ({assetLabel})</span>
                <input
                  type="text"
                  inputMode="decimal"
                  required
                  placeholder="e.g. 2.50"
                  value={unitPrice}
                  onChange={(e) => setUnitPrice(e.target.value)}
                  className={inputClass}
                />
              </label>
              <label className="block">
                <span className="text-xs text-gray-500">Linked wallet</span>
                {wallets.length > 0 ? (
                  <select
                    value={effectiveWallet}
                    onChange={(e) => setSelectedWallet(e.target.value)}
                    className={inputClass}
                  >
                    {wallets.map((w) => (
                      <option key={w.address} value={w.address}>
                        {w.address.slice(0, 8)}...{w.address.slice(-6)}{w.is_primary ? " (Primary)" : ""}
                      </option>
                    ))}
                  </select>
                ) : (
                  <p className="text-xs text-amber-700 dark:text-amber-300">
                    No linked wallet found. <Link to="/web3-commerce" className="underline">Link a wallet</Link> first.
                  </p>
                )}
              </label>
              {estimatedTotal && (
                <p className="text-xs text-gray-600 dark:text-gray-300">
                  Total funding hold: <strong>{estimatedTotal} {assetLabel}</strong>
                </p>
              )}
              <label className="flex items-start gap-2 text-xs text-gray-600 dark:text-gray-300">
                <input
                  type="checkbox"
                  checked={termsAccepted}
                  onChange={(e) => setTermsAccepted(e.target.checked)}
                  className="mt-0.5"
                />
                <span>I accept the disclosed offering terms (hash {termsHash.slice(0, 12)}...).</span>
              </label>
              <button type="submit" disabled={placeBid.isPending || !effectiveWallet} className={primaryButton}>
                {placeBid.isPending ? "Placing bid..." : "Place bid"}
              </button>
            </form>

            {isCreatorOrAdmin && (
              <div className="pt-2">
                <button type="button" onClick={() => void handleClose()} disabled={closeAuction.isPending} className={secondaryButton}>
                  {closeAuction.isPending ? "Closing..." : "Creator / Admin: close and allocate"}
                </button>
              </div>
            )}
            <Link to="/bids" className="block text-center text-xs font-medium text-blue-700 underline dark:text-blue-300">
              View my bids & allocations
            </Link>
          </>
        ) : (
          <Link to={`/?next=${encodeURIComponent(`/offerings/${offeringId}`)}`} className="block text-center text-sm font-medium text-blue-700 underline dark:text-blue-300">
            Sign in to place a bid
          </Link>
        )}

        {errorMsg && <p role="alert" className="text-xs text-red-600 dark:text-red-400">{errorMsg}</p>}
        {feedback && <p role="status" className="text-xs text-green-700 dark:text-green-400">{feedback}</p>}
      </div>
    );
  }

  return (
    <div className="space-y-2 border-t border-gray-200 pt-3 text-sm dark:border-gray-700">
      <p className="font-semibold">
        {status === "closed_funded" ? "Auction closed - target met" : "Auction closed - target missed"}
      </p>
      <dl className="space-y-1 text-xs">
        <div className="flex justify-between"><dt className="text-gray-500">Gross accepted</dt><dd>{auction?.gross_accepted ?? "0"} {assetLabel}</dd></div>
        <div className="flex justify-between"><dt className="text-gray-500">Platform fee</dt><dd>{auction?.platform_fee ?? "0"} {assetLabel}</dd></div>
        <div className="flex justify-between"><dt className="text-gray-500">Creator net proceeds</dt><dd>{auction?.creator_net_proceeds ?? "0"} {assetLabel}</dd></div>
        <div className="flex justify-between"><dt className="text-gray-500">Remaining fractions</dt><dd>{auction?.remaining_fractions ?? 0}</dd></div>
      </dl>
      {isAuthenticated && status === "closed_funded" && (
        <MonthlyReportsPanel
          offeringId={offeringId}
          assetLabel={assetLabel}
          isCreatorOrAdmin={isCreatorOrAdmin}
        />
      )}
      {isAuthenticated && (
        <Link to="/bids" className="block text-xs font-medium text-blue-700 underline dark:text-blue-300">
          View my allocations & payouts
        </Link>
      )}
    </div>
  );
}

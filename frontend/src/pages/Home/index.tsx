import { Link } from "react-router-dom";
import PageMeta from "../../components/common/PageMeta";
import { useMyBids } from "../../hooks/useAuctions";
import { usePublicOfferings } from "../../hooks/usePublicOfferings";
import { useMyEntitlements } from "../../hooks/useServicing";
import { useUserProfile } from "../../hooks/userProfile";
import { useSupabaseAuth } from "../../providers/SupabaseAuthProvider";

const card = "rounded-xl border border-gray-200 bg-white p-5 dark:border-gray-800 dark:bg-white/[0.03]";

export default function Home() {
  const { user } = useSupabaseAuth();
  const profile = useUserProfile();
  const offerings = usePublicOfferings(0, "");
  const bids = useMyBids();
  const entitlements = useMyEntitlements();

  const kycClear = profile?.verification?.kyc_status === "clear";
  const walletCount = profile?.wallets?.linked_count ?? 0;
  const isCreator = Boolean(profile?.roles?.includes("creator") || profile?.roles?.includes("admin"));
  const activeBids = (bids.data ?? []).filter((b) => b.status === "active").length;
  const allocatedBids = (bids.data ?? []).filter((b) => b.status === "allocated").length;
  const claimablePayouts = (entitlements.data ?? []).filter((e) => e.status === "payable").length;

  return (
    <>
      <PageMeta
        title="Dashboard | TheBlueMaroon"
        description="Manage creator offerings, pay-as-bid auctions, wallet and KYC readiness, and monthly profit distributions."
      />

      <div className="space-y-6">
        <section className={card}>
          <p className="text-xs font-semibold uppercase tracking-wide text-blue-700 dark:text-blue-300">
            TheBlueMaroon Member Workspace
          </p>
          <h1 className="mt-1 text-2xl font-semibold text-gray-900 dark:text-white">
            Welcome{user?.email ? `, ${user.email}` : ""}
          </h1>
          <p className="mt-2 max-w-2xl text-sm text-gray-600 dark:text-gray-400">
            Complete wallet and identity verification, launch creator offerings, participate in pay-as-bid auctions, and track monthly profit distributions.
          </p>
          <div className="mt-4 flex flex-wrap gap-3">
            <Link to="/explore" className="rounded-lg bg-blue-700 px-4 py-2 text-sm font-medium text-white hover:bg-blue-800">
              Explore offerings
            </Link>
            <Link to="/web3-commerce" className="rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 dark:border-gray-700 dark:text-gray-200 dark:hover:bg-gray-800">
              Wallet & KYC setup
            </Link>
            <Link to="/offerings/drafts" className="rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 dark:border-gray-700 dark:text-gray-200 dark:hover:bg-gray-800">
              My offerings
            </Link>
            <Link to="/bids" className="rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 dark:border-gray-700 dark:text-gray-200 dark:hover:bg-gray-800">
              My bids & payouts
            </Link>
          </div>
        </section>

        <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className={card}>
            <p className="text-xs uppercase text-gray-500">Identity (KYC)</p>
            <p className="mt-1 text-lg font-semibold text-gray-900 dark:text-white">
              {kycClear ? "Verified" : profile?.verification?.kyc_status ? profile.verification.kyc_status : "Not started"}
            </p>
            <Link to="/web3-commerce" className="mt-2 inline-block text-xs font-medium text-blue-700 underline dark:text-blue-300">
              Manage verification
            </Link>
          </div>
          <div className={card}>
            <p className="text-xs uppercase text-gray-500">Linked Wallets</p>
            <p className="mt-1 text-lg font-semibold text-gray-900 dark:text-white">{walletCount}</p>
            <Link to="/web3-commerce" className="mt-2 inline-block text-xs font-medium text-blue-700 underline dark:text-blue-300">
              Link or inspect wallets
            </Link>
          </div>
          <div className={card}>
            <p className="text-xs uppercase text-gray-500">Creator Status</p>
            <p className="mt-1 text-lg font-semibold text-gray-900 dark:text-white">
              {isCreator ? "Approved creator" : "Member"}
            </p>
            <Link to={isCreator ? "/offerings/drafts" : "/creator-application"} className="mt-2 inline-block text-xs font-medium text-blue-700 underline dark:text-blue-300">
              {isCreator ? "Create or manage offerings" : "Apply to become a creator"}
            </Link>
          </div>
          <div className={card}>
            <p className="text-xs uppercase text-gray-500">Bids & Payouts</p>
            <p className="mt-1 text-lg font-semibold text-gray-900 dark:text-white">
              {activeBids} active / {allocatedBids} allocated
            </p>
            <Link to="/bids" className="mt-2 inline-block text-xs font-medium text-blue-700 underline dark:text-blue-300">
              {claimablePayouts > 0 ? `${claimablePayouts} payout(s) ready to claim` : "View bids & distributions"}
            </Link>
          </div>
        </section>

        <section className={card}>
          <div className="flex items-center justify-between gap-4">
            <h2 className="text-lg font-semibold text-gray-900 dark:text-white">Published offerings</h2>
            <Link to="/explore" className="text-sm font-medium text-blue-700 underline dark:text-blue-300">
              View all
            </Link>
          </div>
          {offerings.isLoading ? (
            <p className="mt-3 text-sm text-gray-500">Loading offerings...</p>
          ) : (offerings.data?.items.length ?? 0) === 0 ? (
            <p className="mt-3 text-sm text-gray-500">
              No public offerings have been published yet. Creators can draft and publish offerings from My offerings.
            </p>
          ) : (
            <div className="mt-4 grid gap-4 md:grid-cols-2 lg:grid-cols-3">
              {offerings.data!.items.slice(0, 6).map((item) => (
                <article key={item.id} className="rounded-lg border border-gray-200 p-4 dark:border-gray-700">
                  <h3 className="font-semibold text-gray-900 dark:text-white">
                    <Link to={`/offerings/${encodeURIComponent(item.id)}`} className="hover:underline">
                      {item.title}
                    </Link>
                  </h3>
                  <p className="mt-1 text-xs text-gray-500">
                    By {item.public_creator_name} ({item.creator_type} creator)
                  </p>
                  <p className="mt-2 line-clamp-2 text-sm text-gray-600 dark:text-gray-300">{item.summary}</p>
                  <Link
                    to={`/offerings/${encodeURIComponent(item.id)}`}
                    className="mt-3 inline-block text-xs font-medium text-blue-700 underline dark:text-blue-300"
                  >
                    Open offering
                  </Link>
                </article>
              ))}
            </div>
          )}
        </section>
      </div>
    </>
  );
}

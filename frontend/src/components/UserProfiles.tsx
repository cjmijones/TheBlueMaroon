import { Link } from "react-router-dom";
import PageBreadcrumb from "../components/common/PageBreadCrumb";
import PageMeta from "../components/common/PageMeta";
import { useLinkedWallets } from "../hooks/useAuctions";
import { useUserProfile } from "../hooks/userProfile";
import { useSupabaseAuth } from "../providers/SupabaseAuthProvider";

export default function UserProfiles() {
  const { user } = useSupabaseAuth();
  const profile = useUserProfile();
  const walletsQuery = useLinkedWallets(user?.id, Boolean(user));
  const primaryWallet =
    walletsQuery.data?.find((w) => w.is_primary)?.address
    ?? walletsQuery.data?.[0]?.address
    ?? null;

  return (
    <>
      <PageMeta
        title="Profile | TheBlueMaroon"
        description="Review your TheBlueMaroon account identity, roles, KYC status, and linked wallets."
      />
      <PageBreadcrumb pageTitle="Profile" />
      <div className="space-y-6 rounded-2xl border border-gray-200 bg-white p-5 dark:border-gray-800 dark:bg-white/[0.03] lg:p-6">
        <div>
          <h3 className="text-lg font-semibold text-gray-800 dark:text-white/90">
            Account overview
          </h3>
          <p className="mt-1 text-sm text-gray-500 dark:text-gray-400">
            Authenticated identity and eligibility state synced from the application API.
          </p>
        </div>

        <dl className="grid gap-4 text-sm sm:grid-cols-2">
          <div className="rounded-xl border border-gray-200 p-4 dark:border-gray-800">
            <dt className="text-xs text-gray-500">Email</dt>
            <dd className="mt-1 font-medium text-gray-900 dark:text-white">{profile?.email ?? user?.email ?? "Unavailable"}</dd>
          </div>
          <div className="rounded-xl border border-gray-200 p-4 dark:border-gray-800">
            <dt className="text-xs text-gray-500">Display Name</dt>
            <dd className="mt-1 font-medium text-gray-900 dark:text-white">{profile?.name ?? "Not set"}</dd>
          </div>
          <div className="rounded-xl border border-gray-200 p-4 dark:border-gray-800">
            <dt className="text-xs text-gray-500">Roles</dt>
            <dd className="mt-1 font-medium text-gray-900 dark:text-white">
              {profile?.roles?.length ? profile.roles.join(", ") : "member"}
            </dd>
          </div>
          <div className="rounded-xl border border-gray-200 p-4 dark:border-gray-800">
            <dt className="text-xs text-gray-500">KYC Status</dt>
            <dd className="mt-1 font-medium text-gray-900 dark:text-white">
              {profile?.verification?.kyc_status ?? "not_started"}
            </dd>
          </div>
          <div className="rounded-xl border border-gray-200 p-4 dark:border-gray-800 sm:col-span-2">
            <dt className="text-xs text-gray-500">Primary Linked Wallet</dt>
            <dd className="mt-1 break-all font-mono text-xs text-gray-900 dark:text-white">
              {primaryWallet ?? "No wallet linked"}
            </dd>
          </div>
        </dl>

        <div className="flex flex-wrap gap-3 pt-2">
          <Link to="/web3-commerce" className="rounded-lg bg-blue-700 px-4 py-2 text-sm font-medium text-white hover:bg-blue-800">
            Manage wallet & KYC
          </Link>
          <Link to="/creator-application" className="rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 dark:border-gray-700 dark:text-gray-200 dark:hover:bg-gray-800">
            Creator application
          </Link>
          <Link to="/bids" className="rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 dark:border-gray-700 dark:text-gray-200 dark:hover:bg-gray-800">
            My bids & payouts
          </Link>
        </div>
      </div>
    </>
  );
}

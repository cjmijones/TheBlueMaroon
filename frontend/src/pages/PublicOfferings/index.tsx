import { FormEvent, useContext, useState } from "react";
import { QueryClientContext, QueryClientProvider } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import PageMeta from "../../components/common/PageMeta";
import AuctionFundingPanel from "../../components/offerings/AuctionFundingPanel";
import { usePublicAuction } from "../../hooks/useAuctions";
import { useSupabaseAuth } from "../../providers/SupabaseAuthProvider";
import { formatShare, PublicOfferingError, publicOfferingClient, usePublicOffering, usePublicOfferings } from "../../hooks/usePublicOfferings";

const secondary = "rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50 dark:border-gray-600 dark:text-gray-200 dark:hover:bg-gray-800";
const panel = "rounded-xl border border-gray-200 bg-white p-5 dark:border-gray-700 dark:bg-gray-900";

function PublicLayout({ children }: { children: React.ReactNode }) {
  const { isAuthenticated } = useSupabaseAuth();
  return <div className="min-h-screen bg-gray-50 text-gray-900 dark:bg-gray-950 dark:text-white"><header className="border-b border-gray-200 bg-white dark:border-gray-700 dark:bg-gray-900"><nav aria-label="Main navigation" className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-5 py-4"><Link to={isAuthenticated ? "/dashboard" : "/explore"} className="text-lg font-semibold">TheBlueMaroon</Link><div className="flex flex-wrap items-center gap-4 text-sm font-medium"><Link to="/explore">Browse offerings</Link>{isAuthenticated ? <><Link to="/dashboard">Dashboard</Link><Link to="/bids">My bids</Link><Link to="/offerings/drafts">My offerings</Link><Link to="/web3-commerce">Wallet & KYC</Link></> : <Link to="/">Sign in</Link>}</div></nav></header><main className="mx-auto max-w-6xl px-5 py-10">{children}</main></div>;
}

function formatTimestamp(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Unavailable" : date.toLocaleString(undefined, { year: "numeric", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short" });
}

function CatalogResults({ offset, search, setOffset }: { offset: number; search: string; setOffset: (value: number) => void }) {
  const offerings = usePublicOfferings(offset, search);
  if (!offerings.isFetchedAfterMount && !offerings.isError) return <p className="text-sm text-gray-500">Loading offerings...</p>;
  if (offerings.isError || !offerings.data) return <div role="alert" className={panel}><p>Could not load offerings.</p><button className={`${secondary} mt-3`} onClick={() => void offerings.refetch()}>Retry</button></div>;
  return <>{offerings.data.items.length === 0 ? <div className={panel}><h2 className="font-semibold">No offerings found</h2><p className="mt-2 text-sm text-gray-600 dark:text-gray-400">Try another search or check back later.</p></div> : <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{offerings.data.items.map((item) => <article key={item.id} className={`${panel} flex flex-col gap-3`}><p className="text-xs font-semibold uppercase tracking-wide text-blue-700 dark:text-blue-300">Planned content - funding not open</p><h2 className="text-lg font-semibold"><Link className="hover:underline" to={`/offerings/${encodeURIComponent(item.id)}`}>{item.title}</Link></h2><p className="text-sm text-gray-600 dark:text-gray-400">By {item.public_creator_name} ({item.creator_type === "business" ? "business" : "individual"} creator)</p><p className="whitespace-pre-wrap break-words text-sm text-gray-700 dark:text-gray-300">{item.summary}</p><dl className="mt-auto space-y-1 text-sm"><div><dt className="inline text-gray-500">Proposed profit share: </dt><dd className="inline">{formatShare(item.revenue_share_bps)}</dd></div><div><dt className="inline text-gray-500">Rights duration: </dt><dd className="inline">{item.duration_months} months</dd></div><div><dt className="inline text-gray-500">Funding target / maximum: </dt><dd className="inline">{item.funding_target} / {item.funding_maximum} {item.proposed_payment_asset}</dd></div><div><dt className="inline text-gray-500">Published: </dt><dd className="inline">{formatTimestamp(item.published_at)}</dd></div></dl><Link className="text-sm font-medium text-blue-700 underline dark:text-blue-300" to={`/offerings/${encodeURIComponent(item.id)}`}>View offering</Link></article>)}</div>}
    <p className="text-sm text-gray-500 dark:text-gray-400">Open an offering to see its proposed deadline and expense disclosure.</p>{offerings.data.total > 12 && <div className="flex gap-2"><button className={secondary} disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 12))}>Previous</button><button className={secondary} disabled={offset + 12 >= offerings.data.total} onClick={() => setOffset(offset + 12)}>Next</button></div>}</>;
}

function Catalog() {
  const [input, setInput] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const submit = (event: FormEvent) => { event.preventDefault(); setSearch(input.trim()); setOffset(0); };
  return <PublicLayout><PageMeta title="Explore offerings | TheBlueMaroon" description="Explore planned content offerings from creators." /><div className="space-y-7"><div><p className="text-sm font-semibold text-blue-700 dark:text-blue-300">Discover planned content</p><h1 className="mt-1 text-3xl font-semibold">Explore offerings</h1><p className="mt-2 max-w-2xl text-sm text-gray-600 dark:text-gray-400">Explore proposed profit rights for creators' upcoming content. Funding is not open for these offerings.</p></div><form onSubmit={submit} className="flex max-w-xl gap-2"><label className="sr-only" htmlFor="offering-search">Search offerings</label><input id="offering-search" className="min-w-0 flex-1 rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm dark:border-gray-600 dark:bg-gray-800" value={input} onChange={(event) => setInput(event.target.value)} placeholder="Search by title or creator" /><button className={secondary}>Search</button></form><CatalogResults key={JSON.stringify([offset, search])} offset={offset} search={search} setOffset={setOffset} /></div></PublicLayout>;
}

function safeLink(value: string | null) {
  if (!value) return null;
  try { const url = new URL(value); return ["http:", "https:"].includes(url.protocol) ? url.href : null; } catch { return null; }
}

function DetailForId({ id }: { id: string }) {
  const offering = usePublicOffering(id);
  const auction = usePublicAuction(id);
  if (!offering.isFetchedAfterMount && !offering.isError) return <PublicLayout><PageMeta title="Offering | TheBlueMaroon" description="Planned content offering." /><p>Loading offering...</p></PublicLayout>;
  if (offering.isError || !offering.data) return <PublicLayout><PageMeta title="Offering unavailable | TheBlueMaroon" description="Offering unavailable." /><div role="alert" className={panel}><h1 className="text-xl font-semibold">{offering.error instanceof PublicOfferingError && offering.error.status === 404 ? "Offering not found" : "Offering unavailable"}</h1><p className="mt-2 text-sm text-gray-600 dark:text-gray-400">This offering may not be public or may no longer be available.</p><Link to="/explore" className="mt-4 inline-block text-sm font-medium text-blue-700 underline dark:text-blue-300">Back to offerings</Link></div></PublicLayout>;
  const item = offering.data;
  const contentLink = safeLink(item.content_reference);
  const statusBanner = auction.data?.status === "open"
    ? "Planned content - auction open"
    : auction.data?.status === "closed_funded"
      ? "Planned content - funded"
      : auction.data?.status === "closed_failed"
        ? "Planned content - target missed"
        : "Planned content - funding not open";
  return <PublicLayout><PageMeta title={`${item.title} | TheBlueMaroon`} description={item.description.slice(0, 160) || "Planned content offering."} /><div className="space-y-6"><Link to="/explore" className="text-sm font-medium text-blue-700 underline dark:text-blue-300">Back to offerings</Link><div><p className="text-sm font-semibold text-blue-700 dark:text-blue-300">{statusBanner}</p><h1 className="mt-2 break-words text-3xl font-semibold">{item.title}</h1><p className="mt-2 text-gray-600 dark:text-gray-400">By {item.public_creator_name} ({item.creator_type === "business" ? "business" : "individual"} creator)</p></div><div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_320px]"><section className={`${panel} space-y-5`}><div><h2 className="font-semibold">About the content</h2><p className="mt-2 whitespace-pre-wrap break-words text-sm text-gray-700 dark:text-gray-300">{item.description}</p></div>{contentLink && <a href={contentLink} target="_blank" rel="noopener noreferrer" className="inline-block text-sm font-medium text-blue-700 underline dark:text-blue-300">View content reference</a>}<div><h2 className="font-semibold">Proposed expense categories and caps</h2><p className="mt-2 whitespace-pre-wrap break-words text-sm text-gray-700 dark:text-gray-300">{item.expense_policy}</p></div><div><h2 className="font-semibold">Terms record</h2><p className="mt-2 break-all text-xs text-gray-500">Policy version {item.policy_version} - terms hash {item.terms_hash}</p></div></section><aside className={`${panel} space-y-3`}><h2 className="font-semibold">Proposed terms</h2><dl className="space-y-3 text-sm"><div><dt className="text-gray-500">Profit share offered</dt><dd>{formatShare(item.revenue_share_bps)}</dd></div><div><dt className="text-gray-500">Rights duration</dt><dd>{item.duration_months} months</dd></div><div><dt className="text-gray-500">Funding target</dt><dd>{item.funding_target} {item.proposed_payment_asset}</dd></div><div><dt className="text-gray-500">Funding maximum</dt><dd>{item.funding_maximum} {item.proposed_payment_asset}</dd></div><div><dt className="text-gray-500">Proposed deadline</dt><dd>{formatTimestamp(item.funding_deadline)}</dd></div><div><dt className="text-gray-500">Published</dt><dd>{formatTimestamp(item.published_at)}</dd></div></dl><AuctionFundingPanel offeringId={item.id} termsHash={item.terms_hash} paymentAssetLabel={item.proposed_payment_asset} /></aside></div></div></PublicLayout>;
}

function Detail() { const { id = "" } = useParams(); return <DetailForId key={id} id={id} />; }

function WithOptionalQueryClient({ children }: { children: React.ReactNode }) {
  const existing = useContext(QueryClientContext);
  return existing ? <>{children}</> : <QueryClientProvider client={publicOfferingClient}>{children}</QueryClientProvider>;
}

export function PublicCatalog() { return <WithOptionalQueryClient><Catalog /></WithOptionalQueryClient>; }
export function PublicOfferingPage() { return <WithOptionalQueryClient><Detail /></WithOptionalQueryClient>; }

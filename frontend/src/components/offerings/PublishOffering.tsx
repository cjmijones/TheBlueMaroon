import axios from "axios";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { OfferingDraft, usePublicationControls } from "../../hooks/useOfferingDrafts";
import { formatShare } from "../../hooks/usePublicOfferings";

const input = "mt-1 w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm text-gray-900 focus:border-blue-500 focus:outline-none dark:border-gray-600 dark:bg-gray-800 dark:text-white";
const button = "rounded-lg bg-blue-700 px-4 py-2 text-sm font-medium text-white hover:bg-blue-800 disabled:cursor-not-allowed disabled:opacity-50";

function errorText(error: unknown) {
  if (axios.isAxiosError(error)) {
    const detail: unknown = error.response?.data?.detail;
    if (typeof detail === "string" && detail.length <= 300) return detail;
    if (Array.isArray(detail)) {
      const messages = detail.map((item: unknown) => typeof item === "object" && item !== null && "msg" in item ? String(item.msg) : "").filter(Boolean).slice(0, 3);
      if (messages.length) return messages.join("; ");
    }
    if (error.response?.status === 503) return "Publication is unavailable because no active policy is configured.";
    if (error.response?.status === 409) return "The draft, policy, or eligibility changed. Reload and review the latest information.";
    if (error.response?.status === 403) return "Creator approval, identity verification, or the linked wallet could not be confirmed.";
    if (error.response?.status === 422) return "Complete the proposed terms and check them against the active policy.";
  }
  return "Could not publish this offering. Review the draft and try again.";
}

export default function PublishOffering({ draft, userId, token, dirty, disabled, onBusy, onPublished, onReload }: { draft: OfferingDraft; userId: string; token: string; dirty: boolean; disabled: boolean; onBusy: (busy: boolean) => void; onPublished: () => void; onReload: () => void }) {
  const { policy, wallets, publish } = usePublicationControls(userId, token, draft.id, true);
  const [name, setName] = useState("");
  const [wallet, setWallet] = useState("");
  const [error, setError] = useState("");
  const [refreshOffered, setRefreshOffered] = useState(false);
  const active = useRef(true);
  const pending = useRef(false);
  const selectedWallet = Boolean(wallet && wallets.data?.some((item) => item.address === wallet));
  useEffect(() => { active.current = true; return () => { active.current = false; }; }, []);
  const submit = async () => {
    if (pending.current || dirty || disabled || publish.isPending) return;
    if (!name.trim() || !selectedWallet) { setError("Choose a linked wallet and enter the public creator name."); return; }
    pending.current = true; onBusy(true); setError(""); setRefreshOffered(false);
    try {
      await publish.mutateAsync({ expected_version: draft.version, wallet_address: wallet, public_creator_name: name.trim() });
      if (active.current) onPublished();
    } catch (err) { if (active.current) { setError(errorText(err)); if (axios.isAxiosError(err) && err.response?.status === 409) setRefreshOffered(true); } }
    finally { pending.current = false; if (active.current) onBusy(false); }
  };
  const activePolicy = policy.data?.active_policy;
  return <section className="space-y-4 rounded-xl border border-blue-200 bg-blue-50 p-5 dark:border-blue-900 dark:bg-gray-900"><div><h2 className="text-lg font-semibold text-gray-900 dark:text-white">Publish offering</h2><p className="mt-1 text-sm text-gray-600 dark:text-gray-400">Publication makes the information below public. Funding starts closed until you open the pay-as-bid auction on the published offering page. Creator approval, identity verification, wallet linking, and the current policy are checked when you publish.</p></div>
    {policy.isPending ? <p className="text-sm text-gray-500">Loading publication policy...</p> : policy.isError ? <div><p role="alert" className="text-sm text-red-700">Could not load the publication policy.</p><button type="button" className="mt-2 text-sm text-blue-700 underline dark:text-blue-300" onClick={() => void policy.refetch()}>Retry policy</button></div> : !activePolicy ? <p role="status" className="text-sm text-gray-700 dark:text-gray-300">Publication is unavailable until an active policy is configured.</p> : <div className="space-y-1 text-sm text-gray-700 dark:text-gray-300"><p className="font-medium">Current policy: version {activePolicy.version}</p><p>Profit share: {formatShare(activePolicy.rules.min_share_bps)} to {formatShare(activePolicy.rules.max_share_bps)}. Duration: {activePolicy.rules.min_duration_months} to {activePolicy.rules.max_duration_months} months.</p><p>Target minimum: {activePolicy.rules.min_funding_target}; maximum raise limit: {activePolicy.rules.max_funding_maximum}, in units of the proposed payment label.</p><p>Deadline: {activePolicy.rules.min_deadline_hours} to {activePolicy.rules.max_deadline_hours} hours from publication. Proposed labels: {activePolicy.rules.allowed_payment_labels.join(", ") || "none"}.</p></div>}
    <div className="grid gap-4 sm:grid-cols-2"><label className="block text-sm font-medium text-gray-700 dark:text-gray-200">Public creator name<input className={input} maxLength={200} value={name} disabled={disabled || publish.isPending} onChange={(event) => setName(event.target.value)} /></label><label className="block text-sm font-medium text-gray-700 dark:text-gray-200">Linked wallet<select className={input} value={wallet} disabled={disabled || publish.isPending || wallets.isPending || wallets.isError} onChange={(event) => setWallet(event.target.value)}><option value="">Choose a linked wallet</option>{wallets.data?.map((item) => <option key={`${item.address}-${item.chain_id}`} value={item.address}>{item.ens_name || item.address} (chain {item.chain_id})</option>)}</select></label></div>
    <p className="text-sm text-gray-600 dark:text-gray-400">For a business creator, use the reviewed business name from the approved creator application as the public creator name.</p>
    {wallets.isError ? <div><p role="alert" className="text-sm text-red-700">Could not load linked wallets.</p><button type="button" className="text-sm text-blue-700 underline dark:text-blue-300" onClick={() => void wallets.refetch()}>Retry wallets</button></div> : wallets.data?.length === 0 && <p className="text-sm text-gray-600 dark:text-gray-400">No linked wallets found. <Link to="/web3-commerce" className="text-blue-700 underline dark:text-blue-300">Link a wallet</Link> before publishing.</p>}
    <div className="space-y-3 rounded-lg bg-white p-4 dark:bg-gray-800"><h3 className="font-semibold text-gray-900 dark:text-white">Public preview</h3><p className="text-sm text-gray-600 dark:text-gray-400">These are the saved draft details that will be visible to everyone.</p><dl className="space-y-3 text-sm"><div><dt className="font-medium">Public creator name</dt><dd className="break-words">{name.trim() || "Not entered"}</dd></div><div><dt className="font-medium">Title</dt><dd className="break-words">{draft.title}</dd></div><div><dt className="font-medium">Description</dt><dd className="whitespace-pre-wrap break-words">{draft.description || "Not entered"}</dd></div><div><dt className="font-medium">Expense disclosure</dt><dd className="whitespace-pre-wrap break-words">{draft.expense_policy || "Not entered"}</dd></div><div><dt className="font-medium">Content link</dt><dd className="break-all">{draft.content_reference || "Not entered"}</dd></div><div><dt className="font-medium">Proposed terms</dt><dd>{draft.revenue_share_bps === null ? "Share not set" : formatShare(draft.revenue_share_bps)}; {draft.duration_months ?? "duration not set"} months; target {draft.funding_target ?? "not set"}, maximum {draft.funding_maximum ?? "not set"} {draft.proposed_payment_asset ?? ""}; deadline {draft.funding_deadline ? new Date(draft.funding_deadline).toLocaleString() : "not set"}.</dd></div></dl></div>
    {dirty && <p className="text-sm text-gray-600 dark:text-gray-400">Save your draft changes before publishing.</p>}
    {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800 dark:bg-red-950 dark:text-red-200">{error}</p>}
    {refreshOffered && <button type="button" disabled={disabled || publish.isPending} onClick={onReload} className="text-sm font-medium text-blue-700 underline dark:text-blue-300">Reload latest draft</button>}
    <button type="button" className={button} disabled={dirty || disabled || publish.isPending || policy.isError || wallets.isError || !activePolicy || !selectedWallet || !name.trim()} onClick={() => void submit()}>{publish.isPending ? "Publishing..." : "Publish offering"}</button>
  </section>;
}

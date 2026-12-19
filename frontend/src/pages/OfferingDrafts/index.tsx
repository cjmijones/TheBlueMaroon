import axios from "axios";
import { FormEvent, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { DraftChanges, OfferingDraft, useOfferingDraft, useOfferingDrafts } from "../../hooks/useOfferingDrafts";
import { useSupabaseAuth } from "../../providers/SupabaseAuthProvider";
import PublishOffering from "../../components/offerings/PublishOffering";

type FormValues = {
  title: string;
  description: string;
  content_reference: string;
  revenue_share_bps: string;
  duration_months: string;
  funding_target: string;
  funding_maximum: string;
  proposed_payment_asset: string;
  funding_deadline: string;
  expense_policy: string;
};

const inputClass = "mt-1 w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm text-gray-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-200 dark:border-gray-600 dark:bg-gray-800 dark:text-white";
const buttonClass = "rounded-lg bg-blue-700 px-4 py-2 text-sm font-medium text-white hover:bg-blue-800 disabled:cursor-not-allowed disabled:opacity-50";
const secondaryClass = "rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50 dark:border-gray-600 dark:text-gray-200 dark:hover:bg-gray-800";

function localDateTime(value: string | null) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const pad = (part: number) => String(part).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

function formFromDraft(draft: OfferingDraft): FormValues {
  const share = draft.revenue_share_bps;
  return {
    title: draft.title,
    description: draft.description,
    content_reference: draft.content_reference ?? "",
    revenue_share_bps: share === null ? "" : `${Math.floor(share / 100)}${share % 100 ? `.${String(share % 100).padStart(2, "0")}` : ""}`,
    duration_months: draft.duration_months?.toString() ?? "",
    funding_target: draft.funding_target ?? "",
    funding_maximum: draft.funding_maximum ?? "",
    proposed_payment_asset: draft.proposed_payment_asset ?? "",
    funding_deadline: localDateTime(draft.funding_deadline),
    expense_policy: draft.expense_policy,
  };
}

function changesFromForm(values: FormValues, original: FormValues): Partial<DraftChanges> {
  const title = values.title.trim();
  if (!title || title.length > 200) throw new Error("Enter a title of up to 200 characters.");
  const link = values.content_reference.trim();
  if (link) {
    try {
      const url = new URL(link);
      if (!["http:", "https:"].includes(url.protocol)) throw new Error();
    } catch {
      throw new Error("Content link must start with http:// or https://.");
    }
  }
  const share = values.revenue_share_bps.trim();
  let bps: number | null = null;
  if (share) {
    if (!/^\d{1,3}(?:\.\d{1,2})?$/.test(share)) throw new Error("Revenue share must have at most two decimal places.");
    const [whole, fractional = ""] = share.split(".");
    bps = Number(whole) * 100 + Number(fractional.padEnd(2, "0"));
    if (bps < 1 || bps > 10000) throw new Error("Revenue share must be between 0.01% and 100%.");
  }
  const duration = values.duration_months.trim();
  const months = duration ? Number(duration) : null;
  if (duration && (!/^\d+$/.test(duration) || !Number.isSafeInteger(months) || months === null || months < 1)) throw new Error("Duration must be a positive whole number of months.");
  for (const [label, amount] of [["Funding target", values.funding_target], ["Funding maximum", values.funding_maximum]]) {
    if (amount.trim() && !/^\d{1,18}(?:\.\d{1,18})?$/.test(amount.trim())) throw new Error(`${label} must contain at most 18 whole and 18 decimal digits.`);
  }
  const asset = values.proposed_payment_asset.trim();
  if (asset.length > 32) throw new Error("Payment asset must be 32 characters or fewer.");
  let deadline: string | null = null;
  if (values.funding_deadline) {
    const parsed = new Date(values.funding_deadline);
    if (Number.isNaN(parsed.getTime())) throw new Error("Enter a valid local funding deadline.");
    deadline = parsed.toISOString();
  }
  const all: DraftChanges = {
    title,
    description: values.description,
    content_reference: link || null,
    revenue_share_bps: bps,
    duration_months: months,
    funding_target: values.funding_target.trim() || null,
    funding_maximum: values.funding_maximum.trim() || null,
    proposed_payment_asset: asset || null,
    funding_deadline: deadline,
    expense_policy: values.expense_policy,
  };
  const changed: Partial<DraftChanges> = {};
  for (const key of Object.keys(values) as (keyof FormValues)[]) {
    if (values[key] !== original[key]) Object.assign(changed, { [key]: all[key] });
  }
  return changed;
}

function errorMessage(error: unknown) {
  if (axios.isAxiosError(error)) {
    if (error.response?.status === 409) return "This draft was changed elsewhere. Your edits are still here; reload the latest version to replace them.";
    if (error.response?.status === 422) return "Some values could not be accepted. Review the fields and try again.";
    return "Could not complete the request. Check your connection and try again.";
  }
  return error instanceof Error ? error.message : "Could not complete the request. Please try again.";
}

function Field({ label, name, value, onChange, type = "text", hint, maxLength }: { label: string; name: keyof FormValues; value: string; onChange: (name: keyof FormValues, value: string) => void; type?: string; hint?: string; maxLength?: number }) {
  return <label className="block text-sm font-medium text-gray-700 dark:text-gray-200">{label}
    <input className={inputClass} name={name} type={type} value={value} onChange={(event) => onChange(name, event.target.value)} maxLength={maxLength} step={type === "datetime-local" ? "1" : undefined} />
    {hint && <span className="mt-1 block text-xs font-normal text-gray-500 dark:text-gray-400">{hint}</span>}
  </label>;
}

function Editor({ initial, requests, userId, token, onDirty, onBusy, disabled }: { initial: OfferingDraft; requests: ReturnType<typeof useOfferingDraft>; userId: string; token: string; onDirty: (dirty: boolean) => void; onBusy: (busy: boolean) => void; disabled: boolean }) {
  const [base, setBase] = useState(initial);
  const [form, setForm] = useState(() => formFromDraft(initial));
  const [original, setOriginal] = useState(() => formFromDraft(initial));
  const [error, setError] = useState("");
  const [conflict, setConflict] = useState(false);
  const [notice, setNotice] = useState("");
  const [reloading, setReloading] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [publishedLocally, setPublishedLocally] = useState(false);
  const alive = useRef(true);
  const submitting = useRef(false);
  const { draft, save } = requests;
  const published = base.status === "published" || (draft.data?.status === "published" && !publishing) || publishedLocally;
  const unsaved = JSON.stringify(form) !== JSON.stringify(original);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const change = (name: keyof FormValues, value: string) => {
    setForm((current) => ({ ...current, [name]: value }));
    onDirty(true);
    setNotice("");
  };
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (submitting.current || save.isPending || conflict || disabled || reloading || publishing || published) return;
    try {
      setError("");
      const changes = changesFromForm(form, original);
      if (!Object.keys(changes).length) { setNotice("No changes to save."); onDirty(false); return; }
      submitting.current = true;
      onBusy(true);
      const saved = await save.mutateAsync({ changes, expectedVersion: base.version });
      if (!alive.current) return;
      const next = formFromDraft(saved);
      setBase(saved); setOriginal(next); setForm(next); setNotice("Draft saved."); onDirty(false);
    } catch (err) {
      if (!alive.current) return;
      if (axios.isAxiosError(err) && err.response?.status === 409) setConflict(true);
      setError(errorMessage(err));
    } finally { submitting.current = false; if (alive.current) onBusy(false); }
  };
  const reload = async () => {
    if (disabled || reloading || save.isPending || publishing) return;
    setReloading(true);
    onBusy(true);
    setError("");
    try {
      const response = await draft.refetch();
      if (!alive.current) return;
      if (response.isError || !response.data) throw response.error ?? new Error("Unable to reload this draft.");
      const next = formFromDraft(response.data);
      setBase(response.data); setOriginal(next); setForm(next); setConflict(false); setNotice("Latest version loaded."); onDirty(false);
    } catch (err) { if (alive.current) setError(errorMessage(err)); }
    finally { if (alive.current) { setReloading(false); onBusy(false); } }
  };
  return <div className="space-y-6"><form onSubmit={submit} className="space-y-6 rounded-xl border border-gray-200 bg-white p-5 shadow-sm dark:border-gray-700 dark:bg-gray-900 sm:p-6">
    <div><p className="text-xs font-semibold uppercase tracking-wide text-blue-700 dark:text-blue-300">{published ? "Published offering" : `Private draft - version ${base.version}`}</p><h2 className="mt-1 text-xl font-semibold text-gray-900 dark:text-white">{published ? "Offering details" : "Edit offering"}</h2><p className="mt-1 text-sm text-gray-500 dark:text-gray-400">{published ? "Published terms are read-only. Funding is not open." : "These terms are proposed and can be incomplete. Publishing will require creator approval and complete terms."}</p>{published && <Link to={`/offerings/${encodeURIComponent(base.id)}`} className="mt-2 inline-block text-sm font-medium text-blue-700 underline dark:text-blue-300">View public offering</Link>}{published && unsaved && <p role="status" className="mt-2 text-sm text-amber-700 dark:text-amber-300">This offering was published elsewhere. Your unsaved edits are preserved below, but cannot be saved to published terms.</p>}</div>
    <fieldset disabled={save.isPending || reloading || disabled || publishing || published} className="space-y-4 disabled:opacity-70">
      <div className="grid gap-4 sm:grid-cols-2"><Field label="Title" name="title" value={form.title} onChange={change} maxLength={200} /><Field label="Content link" name="content_reference" value={form.content_reference} onChange={change} type="url" hint="Optional link to the planned content." /></div>
      <label className="block text-sm font-medium text-gray-700 dark:text-gray-200">Description<textarea className={inputClass} rows={3} value={form.description} onChange={(event) => change("description", event.target.value)} /></label>
      <div className="border-t border-gray-200 pt-5 dark:border-gray-700"><h3 className="text-base font-semibold text-gray-900 dark:text-white">Proposed financial terms</h3><p className="mt-1 text-sm text-gray-500 dark:text-gray-400">These details are optional while you plan your offering.</p></div>
      <div className="grid gap-4 sm:grid-cols-2"><Field label="Profit share offered (%)" name="revenue_share_bps" value={form.revenue_share_bps} onChange={change} hint="Up to two decimal places." /><Field label="Rights duration (months)" name="duration_months" value={form.duration_months} onChange={change} /><Field label="Funding target" name="funding_target" value={form.funding_target} onChange={change} hint="Enter an exact decimal amount." /><Field label="Funding maximum" name="funding_maximum" value={form.funding_maximum} onChange={change} hint="Enter an exact decimal amount." /><Field label="Proposed payment asset" name="proposed_payment_asset" value={form.proposed_payment_asset} onChange={change} maxLength={32} /><Field label="Funding deadline (your local time)" name="funding_deadline" value={form.funding_deadline} onChange={change} type="datetime-local" /></div>
      <label className="block text-sm font-medium text-gray-700 dark:text-gray-200">Proposed expense categories and caps<textarea className={inputClass} rows={4} value={form.expense_policy} onChange={(event) => change("expense_policy", event.target.value)} /></label>
    </fieldset>
    {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800 dark:bg-red-950 dark:text-red-200">{error}</p>}
    {notice && <p role="status" className="text-sm text-green-700 dark:text-green-300">{notice}</p>}
    <div className="flex flex-wrap gap-3">{!published && <button type="submit" className={buttonClass} disabled={save.isPending || conflict || reloading || disabled || publishing}>{save.isPending ? "Saving..." : "Save draft"}</button>}{(conflict || (published && unsaved)) && <button type="button" onClick={() => void reload()} disabled={draft.isFetching || reloading || disabled || publishing} className={secondaryClass}>{reloading ? "Loading..." : "Reload latest and discard my edits"}</button>}</div>
  </form>{!published && <PublishOffering draft={base} userId={userId} token={token} dirty={unsaved} disabled={disabled || reloading || save.isPending || conflict} onBusy={(value) => { setPublishing(value); onBusy(value); }} onPublished={() => { setPublishedLocally(true); onDirty(false); }} onReload={() => void reload()} />}</div>;
}

function SelectedDraft({ id, userId, token, onDirty, onBusy, disabled }: { id: string; userId: string; token: string; onDirty: (dirty: boolean) => void; onBusy: (busy: boolean) => void; disabled: boolean }) {
  const requests = useOfferingDraft(userId, token, id);
  const { draft } = requests;
  const [opened, setOpened] = useState(false);
  useEffect(() => {
    if (draft.isFetchedAfterMount && !draft.isFetching && !draft.isError && draft.data) setOpened(true);
  }, [draft.data, draft.isError, draft.isFetchedAfterMount, draft.isFetching]);
  if (!opened && (!draft.isError || draft.isFetching)) return <p className="p-4 text-sm text-gray-500">Loading draft...</p>;
  if (!opened || !draft.data) return <div className="space-y-3 p-4"><p role="alert" className="text-sm text-red-700">Could not load this draft.</p><button className={secondaryClass} onClick={() => void draft.refetch()}>Retry</button></div>;
  return <div className="space-y-3">{draft.isError && <p role="status" className="text-sm text-red-700 dark:text-red-300">Could not refresh the draft. Your current edits are preserved.</p>}<Editor key={id} initial={draft.data} requests={requests} userId={userId} token={token} onDirty={onDirty} onBusy={onBusy} disabled={disabled} /></div>;
}

function DraftWorkspace({ userId, token }: { userId: string; token: string }) {
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [error, setError] = useState("");
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const alive = useRef(true);
  const creating = useRef(false);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const { list, create } = useOfferingDrafts(userId, token, offset);
  const canLeave = () => !dirty || window.confirm("Discard your unsaved changes?");
  const select = (id: string) => { if (id !== selected && canLeave()) { setDirty(false); setSelected(id); } };
  const createDraft = async (event: FormEvent) => {
    event.preventDefault();
    if (creating.current || create.isPending || busy) return;
    const clean = title.trim();
    if (!clean || clean.length > 200) { setError("Enter a title of up to 200 characters."); return; }
    if (!canLeave()) return;
    setError("");
    creating.current = true;
    try {
      const result = await create.mutateAsync(clean);
      if (!alive.current) return;
      setTitle(""); setDirty(false); setSelected(result.id); setOffset(0);
    } catch (err) { if (alive.current) setError(errorMessage(err)); }
    finally { creating.current = false; }
  };
  return <div className="mx-auto max-w-7xl space-y-6 p-4 sm:p-6">
    <div><p className="text-sm font-semibold text-blue-700 dark:text-blue-300">Creator workspace</p><h1 className="mt-1 text-3xl font-semibold text-gray-900 dark:text-white">My offerings</h1><p className="mt-2 max-w-3xl text-sm text-gray-600 dark:text-gray-400">Plan an offering for one content item. Drafts are private to your account. You can prepare a draft before creator approval.</p><Link className="mt-2 inline-block text-sm font-medium text-blue-700 underline dark:text-blue-300" to="/creator-application">Complete your creator application</Link></div>
    <div className="grid gap-6 lg:grid-cols-[320px_minmax(0,1fr)]">
      <aside className="space-y-5 rounded-xl border border-gray-200 bg-white p-5 dark:border-gray-700 dark:bg-gray-900">
        <form onSubmit={createDraft} className="space-y-3"><label className="block text-sm font-medium text-gray-700 dark:text-gray-200">New draft title<input className={inputClass} value={title} onChange={(event) => setTitle(event.target.value)} maxLength={200} /></label><button className={buttonClass} disabled={create.isPending || busy}>{create.isPending ? "Creating..." : "Create draft"}</button>{error && <p role="alert" className="text-sm text-red-700">{error}</p>}</form>
        <div className="border-t border-gray-200 pt-4 dark:border-gray-700"><h2 className="font-semibold text-gray-900 dark:text-white">Your drafts</h2>
          {list.isPending ? <p className="mt-3 text-sm text-gray-500">Loading drafts...</p> : list.isError ? <div className="mt-3 space-y-2"><p role="alert" className="text-sm text-red-700">Could not load your drafts.</p><button className={secondaryClass} onClick={() => void list.refetch()}>Retry</button></div> : list.data.items.length === 0 ? <p className="mt-3 text-sm text-gray-500">No drafts yet. Create one to get started.</p> : <ul className="mt-3 space-y-2">{list.data.items.map((item) => <li key={item.id}><button type="button" disabled={busy || create.isPending} onClick={() => select(item.id)} aria-current={selected === item.id ? "true" : undefined} className={`w-full rounded-lg px-3 py-2 text-left text-sm ${selected === item.id ? "bg-blue-50 font-semibold text-blue-900 dark:bg-blue-950 dark:text-blue-100" : "text-gray-700 hover:bg-gray-50 dark:text-gray-200 dark:hover:bg-gray-800"}`}><span className="block break-words">{item.title}</span><span className="mt-1 block text-xs font-normal text-gray-500">{item.status === "published" ? "Published" : "Private draft"}</span></button></li>)}</ul>}
          {list.data && list.data.total > 50 && <div className="mt-4 flex items-center gap-2"><button type="button" disabled={offset === 0} className={secondaryClass} onClick={() => setOffset(Math.max(0, offset - 50))}>Previous</button><button type="button" disabled={offset + 50 >= list.data.total} className={secondaryClass} onClick={() => setOffset(offset + 50)}>Next</button></div>}
        </div>
      </aside>
      {selected ? <SelectedDraft key={selected} id={selected} userId={userId} token={token} onDirty={setDirty} onBusy={setBusy} disabled={create.isPending} /> : <div className="flex min-h-64 items-center justify-center rounded-xl border border-dashed border-gray-300 p-6 text-center text-sm text-gray-500 dark:border-gray-600">Create a draft or select one to edit its content and proposed terms.</div>}
    </div>
  </div>;
}

export default function OfferingDrafts() {
  const { user, session } = useSupabaseAuth();
  if (!user || !session?.access_token) return null;
  return <DraftWorkspace key={user.id} userId={user.id} token={session.access_token} />;
}

import axios from "axios";
import { FormEvent, useEffect, useRef, useState } from "react";
import { ApplicationChanges, CreatorApplication as Application, useCreatorApplication } from "../../hooks/useCreatorApplication";
import { useSupabaseAuth } from "../../providers/SupabaseAuthProvider";

type FormValues = Omit<ApplicationChanges, "business_name" | "representative_role" | "content_reference"> & { business_name: string; representative_role: string; content_reference: string };
type Requests = ReturnType<typeof useCreatorApplication>;
const inputClass = "mt-1 w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm text-gray-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-200 dark:border-gray-600 dark:bg-gray-800 dark:text-white";
const primaryClass = "rounded-lg bg-blue-700 px-4 py-2 text-sm font-medium text-white hover:bg-blue-800 disabled:cursor-not-allowed disabled:opacity-50";
const secondaryClass = "rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50 dark:border-gray-600 dark:text-gray-200 dark:hover:bg-gray-800";

function formFrom(application: Application): FormValues {
  return {
    applicant_type: application.applicant_type,
    display_name: application.display_name,
    business_name: application.business_name ?? "",
    representative_role: application.representative_role ?? "",
    creator_summary: application.creator_summary,
    audience_summary: application.audience_summary,
    sample_content_title: application.sample_content_title,
    sample_content_summary: application.sample_content_summary,
    rights_statement: application.rights_statement,
    content_reference: application.content_reference ?? "",
  };
}

function validate(form: FormValues): ApplicationChanges {
  if (!form.display_name.trim() || form.display_name.trim().length > 120) throw new Error("Enter a display name of up to 120 characters.");
  const limits: Array<[string, string, number]> = [["Business name", form.business_name, 200], ["Representative role", form.representative_role, 200], ["Creator description", form.creator_summary, 8000], ["Audience description", form.audience_summary, 4000], ["Sample content title", form.sample_content_title, 200], ["Sample content description", form.sample_content_summary, 8000], ["Rights statement", form.rights_statement, 8000], ["Content link", form.content_reference, 2048]];
  for (const [label, value, limit] of limits) if (value.length > limit) throw new Error(`${label} must be ${limit} characters or fewer.`);
  const link = form.content_reference.trim();
  if (link) {
    try { if (!["http:", "https:"].includes(new URL(link).protocol)) throw new Error(); }
    catch { throw new Error("Content link must start with http:// or https://."); }
  }
  return { ...form, display_name: form.display_name.trim(), business_name: form.business_name.trim() || null, representative_role: form.representative_role.trim() || null, content_reference: link || null };
}

function missingForSubmission(application: Application) {
  const required = [["Creator description", application.creator_summary], ["Audience description", application.audience_summary], ["Sample content title", application.sample_content_title], ["Sample content description", application.sample_content_summary], ["Rights statement", application.rights_statement]];
  if (application.applicant_type === "business") required.push(["Business name", application.business_name ?? ""], ["Representative role", application.representative_role ?? ""]);
  return required.filter(([, value]) => !value.trim()).map(([label]) => label);
}

function errorText(error: unknown) {
  if (axios.isAxiosError(error)) {
    if (error.response?.status === 409) return "This application changed elsewhere. Your edits are still here; reload the latest version to replace them.";
    if (error.response?.status === 422) return "Some information could not be accepted. Review the fields and try again.";
    return "Could not complete the request. Check your connection and try again.";
  }
  return error instanceof Error ? error.message : "Could not complete the request. Please try again.";
}

function Input({ label, value, onChange, maxLength, multiline = false, hint }: { label: string; value: string; onChange: (value: string) => void; maxLength: number; multiline?: boolean; hint?: string }) {
  return <label className="block text-sm font-medium text-gray-700 dark:text-gray-200">{label}
    {multiline ? <textarea className={inputClass} rows={4} value={value} maxLength={maxLength} onChange={(event) => onChange(event.target.value)} /> : <input className={inputClass} value={value} maxLength={maxLength} onChange={(event) => onChange(event.target.value)} />}
    {hint && <span className="mt-1 block text-xs font-normal text-gray-500 dark:text-gray-400">{hint}</span>}
  </label>;
}

function CreateForm({ requests, onCreated }: { requests: Requests; onCreated: (application: Application) => void }) {
  const [type, setType] = useState<"" | "individual" | "business">("");
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [conflict, setConflict] = useState(false);
  const [busy, setBusy] = useState(false);
  const active = useRef(true);
  const pending = useRef(false);
  useEffect(() => { active.current = true; return () => { active.current = false; }; }, []);
  const create = async (event: FormEvent) => {
    event.preventDefault();
    if (pending.current || busy || conflict) return;
    if (!type || !name.trim() || name.trim().length > 120) { setError("Choose an applicant type and enter a display name of up to 120 characters."); return; }
    pending.current = true; setBusy(true); setError("");
    try {
      const created = await requests.create.mutateAsync({ applicant_type: type, display_name: name.trim() });
      if (active.current) onCreated(created);
    } catch (err) {
      if (!active.current) return;
      if (axios.isAxiosError(err) && err.response?.status === 409) setConflict(true);
      setError(errorText(err));
    } finally { pending.current = false; if (active.current) setBusy(false); }
  };
  const reload = async () => {
    if (pending.current || busy) return;
    pending.current = true; setBusy(true); setError("");
    try {
      const result = await requests.application.refetch();
      if (!active.current) return;
      if (result.isError || !result.data) throw result.error ?? new Error("Could not reload your application.");
      if (result.data.application) onCreated(result.data.application);
      else { setConflict(false); setError("No application was found. You can try creating one again."); }
    } catch (err) { if (active.current) setError(errorText(err)); }
    finally { pending.current = false; if (active.current) setBusy(false); }
  };
  return <form onSubmit={create} className="space-y-5 rounded-xl border border-gray-200 bg-white p-5 dark:border-gray-700 dark:bg-gray-900 sm:p-6">
    <div><h2 className="text-xl font-semibold text-gray-900 dark:text-white">Start an application</h2><p className="mt-2 text-sm text-gray-600 dark:text-gray-400">Create a private draft first. You can add details before sending it for review.</p></div>
    <fieldset disabled={busy} className="grid gap-4 sm:grid-cols-2 disabled:opacity-70">
      <label className="block text-sm font-medium text-gray-700 dark:text-gray-200">Applicant type<select className={inputClass} value={type} onChange={(event) => setType(event.target.value as typeof type)}><option value="">Choose one</option><option value="individual">Individual creator</option><option value="business">Business creator</option></select></label>
      <Input label="Display name" value={name} onChange={setName} maxLength={120} />
    </fieldset>
    {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800 dark:bg-red-950 dark:text-red-200">{error}</p>}
    <div className="flex flex-wrap gap-3"><button className={primaryClass} disabled={busy || conflict}>{busy ? "Working..." : "Create application"}</button>{conflict && <button type="button" className={secondaryClass} disabled={busy} onClick={() => void reload()}>Reload existing application and discard these entries</button>}</div>
  </form>;
}

function ApplicationEditor({ initial, requests }: { initial: Application; requests: Requests }) {
  const [base, setBase] = useState(initial);
  const [form, setForm] = useState(() => formFrom(initial));
  const [original, setOriginal] = useState(() => formFrom(initial));
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [conflict, setConflict] = useState(false);
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  const active = useRef(true);
  const dirty = JSON.stringify(form) !== JSON.stringify(original);
  const latest = requests.application.data?.application;
  const locked = base.status === "submitted" || base.status === "approved";
  useEffect(() => { active.current = true; return () => { active.current = false; }; }, []);
  useEffect(() => {
    if (!dirty && !conflict && !busy && latest && latest.version > base.version) {
      const next = formFrom(latest);
      setBase(latest); setOriginal(next); setForm(next);
    }
  }, [base.version, busy, conflict, dirty, latest]);
  const change = (key: keyof FormValues, value: string) => {
    setForm((current) => ({ ...current, [key]: value }));
    setNotice("");
  };
  const apply = (application: Application) => {
    const next = formFrom(application);
    setBase(application); setOriginal(next); setForm(next); setConflict(false);
  };
  const handleError = (err: unknown) => {
    if (axios.isAxiosError(err) && err.response?.status === 409) setConflict(true);
    setError(errorText(err));
  };
  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (pending.current || busy || conflict || locked) return;
    try {
      setError("");
      const all = validate(form);
      const changes: Partial<ApplicationChanges> = {};
      for (const key of Object.keys(form) as (keyof FormValues)[]) if (form[key] !== original[key]) Object.assign(changes, { [key]: all[key] });
      if (!Object.keys(changes).length) { setNotice("No changes to save."); return; }
      pending.current = true; setBusy(true);
      const saved = await requests.save.mutateAsync({ expectedVersion: base.version, changes });
      if (active.current) { apply(saved); setNotice("Application saved."); }
    } catch (err) { if (active.current) handleError(err); }
    finally { pending.current = false; if (active.current) setBusy(false); }
  };
  const submit = async () => {
    if (pending.current || busy || dirty || conflict || locked) return;
    const missing = missingForSubmission(base);
    if (missing.length) { setError(`Complete these fields before submitting: ${missing.join(", ")}.`); return; }
    pending.current = true; setBusy(true); setError(""); setNotice("");
    try {
      const sent = await requests.submit.mutateAsync(base.version);
      if (active.current) { apply(sent); setNotice("Application submitted for review."); }
    } catch (err) { if (active.current) handleError(err); }
    finally { pending.current = false; if (active.current) setBusy(false); }
  };
  const reload = async () => {
    if (pending.current || busy) return;
    pending.current = true; setBusy(true); setError("");
    try {
      const result = await requests.application.refetch();
      if (!active.current) return;
      if (result.isError || !result.data?.application) throw result.error ?? new Error("Could not reload your application.");
      apply(result.data.application); setNotice("Latest version loaded.");
    } catch (err) { if (active.current) setError(errorText(err)); }
    finally { pending.current = false; if (active.current) setBusy(false); }
  };
  const status = { draft: "Draft", submitted: "Submitted for review", changes_requested: "Changes requested", approved: "Approved" }[base.status];
  return <form onSubmit={save} className="space-y-6 rounded-xl border border-gray-200 bg-white p-5 dark:border-gray-700 dark:bg-gray-900 sm:p-6">
    <div><p className="text-xs font-semibold uppercase tracking-wide text-blue-700 dark:text-blue-300">{status} - version {base.version}</p><h2 className="mt-1 text-xl font-semibold text-gray-900 dark:text-white">Your creator application</h2>
      {base.status === "submitted" && <p className="mt-2 text-sm text-gray-600 dark:text-gray-400">Your application is awaiting review. Its details are locked while it is reviewed.</p>}
      {base.status === "approved" && <p className="mt-2 text-sm text-gray-600 dark:text-gray-400">{base.applicant_type === "business" ? "Your creator review is recorded. Permission for a person to act for the organization is assessed separately." : "Your creator review is complete."}</p>}
      {base.status === "changes_requested" && <p className="mt-2 text-sm text-gray-600 dark:text-gray-400">Update your application, save it, and submit it again for review.</p>}
    </div>
    {base.feedback && <div className="rounded-lg bg-blue-50 p-4 dark:bg-blue-950"><h3 className="text-sm font-semibold text-blue-900 dark:text-blue-100">Review feedback</h3><p className="mt-1 whitespace-pre-wrap text-sm text-blue-900 dark:text-blue-100">{base.feedback}</p></div>}
    {requests.application.isError && <p role="status" className="text-sm text-red-700 dark:text-red-300">Could not refresh your application. Your current edits are preserved.</p>}
    {dirty && latest && latest.version > base.version && <p role="status" className="text-sm text-amber-700 dark:text-amber-300">A newer version is available. Your edits are preserved; saving will check for changes.</p>}
    <fieldset disabled={busy || locked} className="space-y-5 disabled:opacity-70">
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="block text-sm font-medium text-gray-700 dark:text-gray-200">Applicant type<select className={inputClass} value={form.applicant_type} onChange={(event) => change("applicant_type", event.target.value)}><option value="individual">Individual creator</option><option value="business">Business creator</option></select></label>
        <Input label="Display name" value={form.display_name} onChange={(value) => change("display_name", value)} maxLength={120} />
      </div>
      {form.applicant_type === "business" && <div className="space-y-4 rounded-lg bg-gray-50 p-4 dark:bg-gray-800"><div><h3 className="font-semibold text-gray-900 dark:text-white">Business and representative</h3><p className="mt-1 text-sm text-gray-600 dark:text-gray-400">Identify the business and explain your role. Authority to act for an organization is reviewed separately.</p></div><div className="grid gap-4 sm:grid-cols-2"><Input label="Business name" value={form.business_name} onChange={(value) => change("business_name", value)} maxLength={200} /><Input label="Representative role" value={form.representative_role} onChange={(value) => change("representative_role", value)} maxLength={200} /></div></div>}
      <div className="border-t border-gray-200 pt-5 dark:border-gray-700"><h3 className="font-semibold text-gray-900 dark:text-white">Creator and audience</h3><p className="mt-1 text-sm text-gray-500 dark:text-gray-400">Tell us about your work and the audience you have built.</p></div>
      <Input label="Creator description" value={form.creator_summary} onChange={(value) => change("creator_summary", value)} maxLength={8000} multiline />
      <Input label="Audience description" value={form.audience_summary} onChange={(value) => change("audience_summary", value)} maxLength={4000} multiline />
      <div className="border-t border-gray-200 pt-5 dark:border-gray-700"><h3 className="font-semibold text-gray-900 dark:text-white">Sample planned content</h3><p className="mt-1 text-sm text-gray-500 dark:text-gray-400">Describe one planned video or other content item you would like us to review.</p></div>
      <Input label="Sample content title" value={form.sample_content_title} onChange={(value) => change("sample_content_title", value)} maxLength={200} />
      <Input label="Sample content description" value={form.sample_content_summary} onChange={(value) => change("sample_content_summary", value)} maxLength={8000} multiline />
      <Input label="Rights statement" value={form.rights_statement} onChange={(value) => change("rights_statement", value)} maxLength={8000} multiline hint="Describe your rights to use and offer interests in this content." />
      <Input label="Content link (optional)" value={form.content_reference} onChange={(value) => change("content_reference", value)} maxLength={2048} hint="Use an http or https link if you have one." />
    </fieldset>
    {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800 dark:bg-red-950 dark:text-red-200">{error}</p>}
    {notice && <p role="status" className="text-sm text-green-700 dark:text-green-300">{notice}</p>}
    {!locked && <div className="space-y-3"><div className="flex flex-wrap gap-3"><button type="submit" className={primaryClass} disabled={busy || conflict}>{busy ? "Working..." : "Save application"}</button><button type="button" className={secondaryClass} disabled={busy || dirty || conflict} onClick={() => void submit()}>{base.status === "changes_requested" ? "Resubmit for review" : "Submit for review"}</button>{conflict && <button type="button" className={secondaryClass} disabled={busy || requests.application.isFetching} onClick={() => void reload()}>Reload latest and discard my edits</button>}</div>{dirty && <p className="text-sm text-gray-500 dark:text-gray-400">Save your changes before submitting for review.</p>}</div>}
    {locked && conflict && <button type="button" className={secondaryClass} disabled={busy || requests.application.isFetching} onClick={() => void reload()}>Reload latest and discard my edits</button>}
  </form>;
}

function Workspace({ userId, token }: { userId: string; token: string }) {
  const requests = useCreatorApplication(userId, token);
  const [initial, setInitial] = useState<Application | null | undefined>(undefined);
  useEffect(() => {
    if (initial === undefined && requests.application.isFetchedAfterMount && !requests.application.isFetching && !requests.application.isError && requests.application.data) setInitial(requests.application.data.application);
  }, [initial, requests.application.data, requests.application.isError, requests.application.isFetchedAfterMount, requests.application.isFetching]);
  let content;
  if (initial === undefined && (!requests.application.isError || requests.application.isFetching)) content = <p className="p-4 text-sm text-gray-500">Loading your application...</p>;
  else if (initial === undefined) content = <div className="space-y-3 p-4"><p role="alert" className="text-sm text-red-700">Could not load your application.</p><button className={secondaryClass} onClick={() => void requests.application.refetch()}>Retry</button></div>;
  else if (initial === null) content = <CreateForm requests={requests} onCreated={setInitial} />;
  else content = <ApplicationEditor initial={initial} requests={requests} />;
  return <div className="mx-auto max-w-4xl space-y-6 p-4 sm:p-6"><div><p className="text-sm font-semibold text-blue-700 dark:text-blue-300">Creator workspace</p><h1 className="mt-1 text-3xl font-semibold text-gray-900 dark:text-white">Creator application</h1><p className="mt-2 text-sm text-gray-600 dark:text-gray-400">Tell us about your work and one planned content item. Your application is private and may be completed in stages.</p><p className="mt-1 text-sm text-gray-600 dark:text-gray-400">Identity verification is checked during approval; it is not required to prepare or submit this application.</p></div>{content}</div>;
}

export default function CreatorApplication() {
  const { user, session } = useSupabaseAuth();
  if (!user || !session?.access_token) return null;
  return <Workspace key={user.id} userId={user.id} token={session.access_token} />;
}

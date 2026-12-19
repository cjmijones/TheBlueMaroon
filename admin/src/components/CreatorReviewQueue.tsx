import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, apiBaseUrl } from "../lib/api";

type ReviewStatus = "submitted" | "changes_requested" | "approved";

export type CreatorReview = {
  id: string;
  applicant_id: string;
  applicant_type: "individual" | "business";
  display_name: string;
  business_name: string | null;
  representative_role: string | null;
  creator_summary: string;
  audience_summary: string;
  sample_content_title: string;
  sample_content_summary: string;
  content_reference: string | null;
  rights_statement: string;
  status: ReviewStatus;
  version: number;
  feedback: string;
  review_notes: string;
  business_identity_notes: string;
  representative_authority_notes: string;
  kyc_clear: boolean;
  content_rights_checked: boolean;
  business_identity_checked: boolean;
  representative_authority_checked: boolean;
  submitted_at: string | null;
  reviewed_at: string | null;
  events: Array<{ id: string; actor_id: string; event_type: string; version: number; created_at: string }>;
};

type ReviewForm = {
  feedback: string;
  review_notes: string;
  business_identity_notes: string;
  representative_authority_notes: string;
  content_rights_checked: boolean;
  business_identity_checked: boolean;
  representative_authority_checked: boolean;
};

function formFromReview(application: CreatorReview): ReviewForm {
  return {
    feedback: application.feedback,
    review_notes: application.review_notes,
    business_identity_notes: application.business_identity_notes,
    representative_authority_notes: application.representative_authority_notes,
    content_rights_checked: application.content_rights_checked,
    business_identity_checked: application.business_identity_checked,
    representative_authority_checked: application.representative_authority_checked,
  };
}

function message(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 409) return "This application changed. Your review notes are preserved. Reload before deciding.";
    if (error.status === 401 || error.status === 403) return "Review access is no longer available. Sign in again or contact an administrator.";
    return error.message;
  }
  return "The review request could not be completed. Please try again.";
}

function safeContentLink(value: string | null) {
  if (!value) return null;
  try {
    const parsed = new URL(value);
    return ["https:", "http:"].includes(parsed.protocol) ? parsed.href : null;
  } catch {
    return null;
  }
}

export default function CreatorReviewQueue({ accessToken, actorId }: { accessToken: string; actorId: string }) {
  const context = useMemo(() => ({ active: true, controller: new AbortController() }), [accessToken, actorId]);
  const [filter, setFilter] = useState<ReviewStatus>("submitted");
  const [offset, setOffset] = useState(0);
  const [items, setItems] = useState<CreatorReview[]>([]);
  const [total, setTotal] = useState(0);
  const [selected, setSelected] = useState<CreatorReview | null>(null);
  const [form, setForm] = useState<ReviewForm | null>(null);
  const [dirty, setDirty] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [busy, setBusy] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [denied, setDenied] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const listGeneration = useRef(0);
  const detailGeneration = useRef(0);
  const deciding = useRef(false);

  useEffect(() => {
    context.active = true;
    return () => {
      context.active = false;
      queueMicrotask(() => { if (!context.active) context.controller.abort(); });
    };
  }, [context]);

  const request = useCallback(async <T,>(path: string, body?: unknown): Promise<T> => {
    if (!context.active || context.controller.signal.aborted) throw new Error("Session changed");
    const response = await fetch(`${apiBaseUrl}${path}`, {
      method: body === undefined ? "GET" : "POST",
      headers: { Authorization: `Bearer ${accessToken}`, ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
      signal: context.controller.signal,
      cache: "no-store",
    });
    if (!context.active) throw new Error("Session changed");
    if (!response.ok) {
      let detail = "The review request could not be completed.";
      try {
        const result = await response.json() as { detail?: unknown };
        if (typeof result.detail === "string") detail = result.detail;
      } catch { detail = "The review request could not be completed."; }
      throw new ApiError(response.status, detail);
    }
    return await response.json() as T;
  }, [accessToken, context]);

  const handleError = useCallback((failure: unknown) => {
    if (!context.active) return;
    if (failure instanceof ApiError && (failure.status === 401 || failure.status === 403)) {
      setDenied(true);
      setItems([]);
      setTotal(0);
      setSelected(null);
      setForm(null);
    }
    setError(message(failure));
  }, [context]);

  const loadList = useCallback(async () => {
    const generation = ++listGeneration.current;
    setLoading(true);
    try {
      const params = new URLSearchParams({ status: filter, limit: "25", offset: String(offset) });
      const result = await request<{ items: CreatorReview[]; total: number }>(`/api/admin/creator-applications?${params}`);
      if (context.active && generation === listGeneration.current) { setItems(result.items); setTotal(result.total); }
    } catch (failure) { if (generation === listGeneration.current) handleError(failure); }
    finally { if (context.active && generation === listGeneration.current) setLoading(false); }
  }, [context, filter, handleError, offset, request]);

  useEffect(() => { void loadList(); }, [loadList]);

  const open = async (id: string, discard = false) => {
    if (busy || denied || (dirty && !discard && !window.confirm("Discard your unsaved review notes?"))) return;
    const generation = ++detailGeneration.current;
    setLoadingDetail(true);
    setError("");
    setNotice("");
    try {
      const result = await request<CreatorReview>(`/api/admin/creator-applications/${encodeURIComponent(id)}`);
      if (!context.active || generation !== detailGeneration.current) return;
      setSelected(result); setForm(formFromReview(result)); setDirty(false); setConflict(false);
    } catch (failure) { if (generation === detailGeneration.current) handleError(failure); }
    finally { if (context.active && generation === detailGeneration.current) setLoadingDetail(false); }
  };

  const decide = async (decision: "approved" | "changes_requested") => {
    if (!selected || !form || busy || loadingDetail || deciding.current || conflict || denied || selected.status !== "submitted" || selected.applicant_id === actorId) return;
    const business = selected.applicant_type === "business";
    if (decision === "approved" && (!selected.kyc_clear || !form.content_rights_checked || !form.review_notes.trim() || (business && (!form.business_identity_checked || !form.representative_authority_checked || !form.business_identity_notes.trim() || !form.representative_authority_notes.trim())))) return;
    if (decision === "changes_requested" && !form.feedback.trim()) return;
    deciding.current = true;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await request<CreatorReview>(`/api/admin/creator-applications/${encodeURIComponent(selected.id)}/review`, { ...form, expected_version: selected.version, decision });
      if (!context.active) return;
      setSelected(result); setForm(formFromReview(result)); setDirty(false);
      setNotice(decision === "approved" ? "Creator review approved." : "Changes requested. The applicant can update and resubmit.");
      await loadList();
    } catch (failure) {
      if (context.active && failure instanceof ApiError && failure.status === 409) setConflict(true);
      handleError(failure);
    } finally { deciding.current = false; if (context.active) setBusy(false); }
  };

  const update = <K extends keyof ReviewForm>(key: K, value: ReviewForm[K]) => {
    setForm((previous) => previous ? { ...previous, [key]: value } : previous);
    setDirty(true); setNotice("");
  };
  const business = selected?.applicant_type === "business";
  const locked = busy || loadingDetail || conflict || selected?.status !== "submitted" || selected?.applicant_id === actorId;
  const canApprove = !locked && selected?.kyc_clear && form?.content_rights_checked && Boolean(form?.review_notes.trim()) && (!business || (form?.business_identity_checked && form.representative_authority_checked && Boolean(form.business_identity_notes.trim()) && Boolean(form.representative_authority_notes.trim())));
  const contentLink = safeContentLink(selected?.content_reference ?? null);

  return <section className="workspace creator-review" aria-label="Creator application review">
    <div className="section-heading"><div><h2>Creator applications</h2><p>Review creator experience, planned content and authority. Identity clearance remains a separate requirement.</p></div>
      <div className="review-controls"><label>Application status<select value={filter} disabled={busy || loadingDetail || denied} onChange={(event) => { setFilter(event.target.value as ReviewStatus); setOffset(0); }}><option value="submitted">Awaiting review</option><option value="changes_requested">Changes requested</option><option value="approved">Approved</option></select></label><button type="button" className="secondary-button" disabled={busy || loading || denied} onClick={() => void loadList()}>Refresh applications</button></div>
    </div>
    {error && <p role="alert" className="review-error">{error}</p>}
    {notice && <p role="status" className="review-notice">{notice}</p>}
    {!denied && <div className="review-layout"><aside aria-label="Application queue">
      {loading ? <p>Loading applications...</p> : items.length ? <ul className="application-list">{items.map((item) => <li key={item.id}><button type="button" className="secondary-button" disabled={busy || loadingDetail} aria-pressed={selected?.id === item.id} onClick={() => void open(item.id)}><strong>{item.display_name}</strong><span>{item.applicant_type} - {item.status.replace(/_/g, " ")}</span></button></li>)}</ul> : <p>No applications in this view.</p>}
      <nav className="pagination" aria-label="Application pages"><button type="button" className="secondary-button" disabled={busy || loading || offset === 0} onClick={() => setOffset(Math.max(0, offset - 25))}>Previous applications</button><span>{total ? `${offset + 1}-${Math.min(offset + 25, total)}` : "0"} of {total}</span><button type="button" className="secondary-button" disabled={busy || loading || offset + 25 >= total} onClick={() => setOffset(offset + 25)}>Next applications</button></nav>
    </aside><div aria-busy={loadingDetail}>
      {loadingDetail && <p role="status">Loading application...</p>}
      {selected && form ? <article className="review-detail"><h3>{selected.display_name}</h3><p>Version {selected.version} - {selected.status.replace(/_/g, " ")}</p>
        <p><strong>Current KYC:</strong> {selected.kyc_clear ? "Clear" : "Not clear - approval is blocked"}</p>
        {selected.applicant_id === actorId && <p role="alert">You cannot review your own application.</p>}
        <dl><dt>Creator experience</dt><dd>{selected.creator_summary}</dd><dt>Audience</dt><dd>{selected.audience_summary}</dd><dt>Planned content</dt><dd>{selected.sample_content_title}</dd><dd>{selected.sample_content_summary}</dd><dt>Rights statement</dt><dd>{selected.rights_statement}</dd>
          {business && <><dt>Business name</dt><dd>{selected.business_name}</dd><dt>Representative role</dt><dd>{selected.representative_role}</dd></>}
        </dl>
        {contentLink && <a href={contentLink} target="_blank" rel="noopener noreferrer">Open submitted content reference</a>}
        {business && <p>Business review is scoped to this application. It does not grant the applicant an individual creator role or establish publishing permission.</p>}
        <fieldset disabled={locked} className="review-form"><legend>Review decision</legend>
          <label><input type="checkbox" checked={form.content_rights_checked} onChange={(event) => update("content_rights_checked", event.target.checked)} />Creator/content rights checked</label>
          {business && <><label><input type="checkbox" checked={form.business_identity_checked} onChange={(event) => update("business_identity_checked", event.target.checked)} />Business identity checked</label><label><input type="checkbox" checked={form.representative_authority_checked} onChange={(event) => update("representative_authority_checked", event.target.checked)} />Representative authority checked</label></>}
          <label>Internal review notes<textarea rows={5} maxLength={8000} value={form.review_notes} onChange={(event) => update("review_notes", event.target.value)} /><span>Record the evidence and checks performed. These notes are visible to reviewers only.</span></label>
          {business && <><label>Business identity evidence notes<textarea rows={3} maxLength={8000} value={form.business_identity_notes} onChange={(event) => update("business_identity_notes", event.target.value)} /></label><label>Representative authority evidence notes<textarea rows={3} maxLength={8000} value={form.representative_authority_notes} onChange={(event) => update("representative_authority_notes", event.target.value)} /></label></>}
          <label>Applicant feedback<textarea rows={3} maxLength={4000} value={form.feedback} onChange={(event) => update("feedback", event.target.value)} /><span>This message is visible to the applicant. Required when requesting changes.</span></label>
        </fieldset>
        <div className="review-actions"><button type="button" className="primary-button" disabled={!canApprove} onClick={() => void decide("approved")}>{busy ? "Saving decision..." : "Approve creator review"}</button><button type="button" className="secondary-button" disabled={locked || !form.feedback.trim()} onClick={() => void decide("changes_requested")}>Request changes</button>{conflict && <button type="button" className="secondary-button" disabled={busy || loadingDetail} onClick={() => void open(selected.id, true)}>Reload application and discard review edits</button>}</div>
        {selected.events.length > 0 && <section aria-label="Creator review history"><h4>Submission and review history</h4><ol>{selected.events.map((event) => <li key={event.id}>{event.event_type.replace(/_/g, " ")} - version {event.version} - {new Date(event.created_at).toLocaleString()}</li>)}</ol></section>}
      </article> : !loadingDetail && <p>Select an application to review its submitted information.</p>}
    </div></div>}
  </section>;
}

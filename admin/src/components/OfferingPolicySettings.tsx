import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, apiBaseUrl } from "../lib/api";

export type PublicationRules = {
  amount_basis: "proposed_asset_units";
  min_share_bps: number;
  max_share_bps: number;
  min_duration_months: number;
  max_duration_months: number;
  min_funding_target: string;
  max_funding_maximum: string;
  min_deadline_hours: number;
  max_deadline_hours: number;
  allowed_payment_labels: string[];
};

export type ActivePublicationPolicy = { id: string; version: string; rules: PublicationRules; created_at: string };

const integerFields = ["min_share_bps", "max_share_bps", "min_duration_months", "max_duration_months", "min_deadline_hours", "max_deadline_hours"] as const;
type IntegerField = typeof integerFields[number];
type Form = Record<IntegerField | "version" | "min_funding_target" | "max_funding_maximum" | "allowed_payment_labels", string>;

function policyForm(policy: ActivePublicationPolicy | null): Form {
  const rules = policy?.rules;
  return {
    version: "",
    min_share_bps: rules?.min_share_bps.toString() ?? "",
    max_share_bps: rules?.max_share_bps.toString() ?? "",
    min_duration_months: rules?.min_duration_months.toString() ?? "",
    max_duration_months: rules?.max_duration_months.toString() ?? "",
    min_funding_target: rules?.min_funding_target ?? "",
    max_funding_maximum: rules?.max_funding_maximum ?? "",
    min_deadline_hours: rules?.min_deadline_hours.toString() ?? "",
    max_deadline_hours: rules?.max_deadline_hours.toString() ?? "",
    allowed_payment_labels: rules?.allowed_payment_labels.join("\n") ?? "",
  };
}

function rulesFromForm(form: Form): PublicationRules {
  const numbers = {} as Record<IntegerField, number>;
  for (const key of integerFields) {
    const value = form[key].trim();
    if (!/^\d+$/.test(value) || !Number.isSafeInteger(Number(value)) || Number(value) < 1) throw new Error("Each share, duration and deadline limit must be a positive whole number.");
    numbers[key] = Number(value);
  }
  for (const value of [form.min_funding_target, form.max_funding_maximum]) {
    if (!/^\d{1,18}(?:\.\d{1,18})?$/.test(value.trim()) || !/[1-9]/.test(value)) throw new Error("Enter positive funding limits using exact decimal amounts.");
  }
  const labels = form.allowed_payment_labels.split("\n").map((value) => value.trim()).filter(Boolean);
  if (!labels.length || labels.length > 20 || labels.some((value) => value.length > 32) || new Set(labels).size !== labels.length) throw new Error("Provide 1 to 20 distinct proposed asset labels, up to 32 characters each.");
  return { ...numbers, amount_basis: "proposed_asset_units", min_funding_target: form.min_funding_target.trim(), max_funding_maximum: form.max_funding_maximum.trim(), allowed_payment_labels: labels };
}

export default function OfferingPolicySettings({ accessToken, actorId }: { accessToken: string; actorId: string }) {
  const context = useMemo(() => ({ active: true, controller: new AbortController() }), [accessToken, actorId]);
  const [activePolicy, setActivePolicy] = useState<ActivePublicationPolicy | null>(null);
  const [form, setForm] = useState<Form>(() => policyForm(null));
  const [loading, setLoading] = useState(true);
  const [known, setKnown] = useState(false);
  const [saving, setSaving] = useState(false);
  const [denied, setDenied] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const operation = useRef(false);
  const loadGeneration = useRef(0);

  useEffect(() => {
    context.active = true;
    return () => {
      context.active = false;
      queueMicrotask(() => { if (!context.active) context.controller.abort(); });
    };
  }, [context]);

  const request = useCallback(async <T,>(body?: unknown): Promise<T> => {
    if (!context.active || context.controller.signal.aborted) throw new Error("Session changed");
    const response = await fetch(`${apiBaseUrl}/api/admin/offering-policy`, {
      method: body === undefined ? "GET" : "POST",
      headers: { Authorization: `Bearer ${accessToken}`, ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
      cache: "no-store", signal: context.controller.signal,
    });
    if (!context.active) throw new Error("Session changed");
    if (!response.ok) {
      let detail = "The offering policy request could not be completed.";
      try {
        const data = await response.json() as { detail?: unknown };
        if (typeof data.detail === "string") detail = data.detail;
        else if (Array.isArray(data.detail)) detail = data.detail.map((entry: { msg?: string }) => entry.msg ?? "Invalid policy value").join("; ");
      } catch { detail = "The offering policy request could not be completed."; }
      throw new ApiError(response.status, detail);
    }
    return await response.json() as T;
  }, [accessToken, context]);

  const failed = useCallback((failure: unknown) => {
    if (!context.active) return;
    if (failure instanceof ApiError && (failure.status === 401 || failure.status === 403)) {
      setDenied(true); setActivePolicy(null); setForm(policyForm(null));
      setError("Policy access is no longer available. Sign in again or contact an administrator.");
    } else setError(failure instanceof Error ? failure.message : "The policy request failed.");
  }, [context]);

  const load = useCallback(async (keepEdits: boolean) => {
    const generation = ++loadGeneration.current;
    setLoading(true); setError("");
    try {
      const result = await request<{ active_policy: ActivePublicationPolicy | null }>();
      if (!context.active || generation !== loadGeneration.current) return;
      setActivePolicy(result.active_policy);
      setKnown(true);
      if (!keepEdits) setForm(policyForm(result.active_policy));
      setConflict(false);
    } catch (failure) { if (generation === loadGeneration.current) failed(failure); }
    finally { if (context.active && generation === loadGeneration.current) setLoading(false); }
  }, [context, failed, request]);

  useEffect(() => { void load(false); }, [load]);

  const activate = async () => {
    if (loading || !known || saving || operation.current || denied || conflict) return;
    try {
      const version = form.version.trim();
      if (!version || version.length > 80) throw new Error("Enter a new version label of up to 80 characters.");
      const rules = rulesFromForm(form);
      operation.current = true;
      setSaving(true); setError(""); setNotice("");
      const saved = await request<ActivePublicationPolicy>({ expected_policy_id: activePolicy?.id ?? null, version, rules });
      if (!context.active) return;
      setActivePolicy(saved); setForm(policyForm(saved));
      setNotice(`Policy ${saved.version} is active.`);
    } catch (failure) {
      if (context.active && failure instanceof ApiError && failure.status === 409) setConflict(true);
      failed(failure);
    } finally { operation.current = false; if (context.active) setSaving(false); }
  };

  const input = (name: keyof Form, label: string, maxLength?: number) => <label>{label}<input value={form[name]} maxLength={maxLength} onChange={(event) => { setForm((current) => ({ ...current, [name]: event.target.value })); setNotice(""); }} /></label>;

  return <section className="workspace offering-policy" aria-label="Offering publication policy">
    <div className="section-heading"><div><h2>Offering publication policy</h2><p>Set explicit limits before creators can publish. Each activation records a new policy version.</p></div></div>
    {loading && <p role="status">Loading publication policy...</p>}
    {!loading && known && !denied && <p>{activePolicy ? `Active version: ${activePolicy.version}` : "No active policy. Publication is unavailable until limits are configured."}</p>}
    {error && <p role="alert" className="review-error">{error}</p>}
    {notice && <p role="status" className="review-notice">{notice}</p>}
    {!denied && <form onSubmit={(event) => { event.preventDefault(); void activate(); }}>
      <fieldset className="policy-fields" disabled={loading || !known || saving}>
        <legend>New publication policy version</legend>
        {input("version", "New policy version label", 80)}
        <div className="policy-grid">{input("min_share_bps", "Minimum offered profit share (basis points)")}{input("max_share_bps", "Maximum offered profit share (basis points)")}{input("min_duration_months", "Minimum rights duration (months)")}{input("max_duration_months", "Maximum rights duration (months)")}</div>
        <p>100 basis points equals 1%. Amount limits below apply separately in units of each proposed asset label, without currency conversion.</p>
        <div className="policy-grid">{input("min_funding_target", "Minimum funding target (proposed asset units)")}{input("max_funding_maximum", "Maximum raise (proposed asset units)")}{input("min_deadline_hours", "Minimum time to deadline (hours)")}{input("max_deadline_hours", "Maximum time to deadline (hours)")}</div>
        <label>Allowed proposed payment labels<textarea rows={3} maxLength={1000} value={form.allowed_payment_labels} onChange={(event) => setForm((current) => ({ ...current, allowed_payment_labels: event.target.value }))} /><span>One label per line. These labels describe proposed terms; payment integration is configured separately.</span></label>
      </fieldset>
      <div className="review-actions"><button type="submit" className="primary-button" disabled={loading || !known || saving || conflict}>{saving ? "Activating..." : "Activate publication policy"}</button><button type="button" className="secondary-button" disabled={loading || saving} onClick={() => void load(true)}>Refresh active version and keep edits</button></div>
      {conflict && <p>The active policy changed or the version label is already used. Refresh the active version, choose a new label if needed, and review your limits before activating.</p>}
    </form>}
  </section>;
}

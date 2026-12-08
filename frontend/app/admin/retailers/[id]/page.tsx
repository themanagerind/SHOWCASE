"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import AdminNav from "@/components/AdminNav";
import { api, rupees } from "@/lib/api";
import { adminError, type AdminPartnerType, dt, type RetailerDetail, useAdminGate, useIsSuperAdmin, VIEW_ONLY_NOTE } from "@/lib/admin";
import { toPaise } from "@/lib/retailer";

const PLANS = ["BASIC", "PRO", "PREMIUM"];
const CYCLES = ["MONTHLY", "YEARLY"];

export default function AdminRetailer() {
  const ok = useAdminGate();
  const isSuper = useIsSuperAdmin(ok);
  const { id } = useParams<{ id: string }>();
  const [d, setD] = useState<RetailerDetail | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [pay, setPay] = useState({ plan_code: "BASIC", billing_cycle: "MONTHLY", reference: "", amount: "" });
  const [graceDays, setGraceDays] = useState("7");
  const [ov, setOv] = useState({ amount: "", reason: "" });
  const [offer, setOffer] = useState({ offer_type: "PERCENT", value: "", plan_code: "", billing_cycle: "", from: "", until: "", reason: "" });
  const [planNow, setPlanNow] = useState("PRO");
  const [types, setTypes] = useState<AdminPartnerType[]>([]);
  const [ptype, setPtype] = useState("");
  useEffect(() => { if (ok) api<AdminPartnerType[]>("/admin/partner-types").then(setTypes, () => {}); }, [ok]);

  const load = useCallback(() => api<RetailerDetail>(`/admin/retailers/${id}`)
    .then((r) => { setD(r); setPtype(r.retailer.partner_type_id ?? ""); }), [id]);
  useEffect(() => { if (ok) load(); }, [ok, load]);

  async function act(label: string, fn: () => Promise<unknown>) {
    setMsg(null);
    try {
      await fn();
      setMsg({ ok: true, text: `${label}: done` });
      await load();
    } catch (e) {
      setMsg({ ok: false, text: `${label}: ${adminError(e)}` });
    }
  }

  if (!ok || !d) return <main><div className="card">Loading…</div></main>;
  const s = d.subscription;
  const post = (path: string, body: unknown, method = "POST") =>
    api(`/admin/retailers/${id}${path}`, { method, body: JSON.stringify(body) });

  return (
    <main className="stack wide">
      <AdminNav />
      <div className="card stack">
        <h1>{d.retailer.shop_name}</h1>
        {d.retailer.deletion_requested_at && (
          <div className="banner warn">
            <b>Shop asked to delete its account</b> on {dt(d.retailer.deletion_requested_at)}. Contact the owner, then a
            SUPER_ADMIN removes the shop (DPDP).
          </div>
        )}
        <div className="muted">{d.retailer.phone} · <span className="cap">{d.retailer.city}</span> · <a href={`/${d.retailer.slug}`}>/{d.retailer.slug}</a></div>
        <div className="note">{d.stats.category} · {d.stats.address} · signed up {dt(d.stats.created_at)} · status: <b>{d.stats.approval_status === "APPROVED" ? "LIVE" : d.stats.approval_status === "PENDING" ? "WAITING FOR GO LIVE" : d.stats.approval_status}</b>
          {d.stats.rejection_reason && <> (reason: {d.stats.rejection_reason})</>}</div>
        <div className="row" style={{ alignItems: "center" }}>
          <div>Partner type: <b>{d.retailer.partner_type_name ?? "not chosen yet"}</b></div>
          {isSuper && (
            <>
              <select aria-label="Change Partner type" value={ptype} onChange={(e) => setPtype(e.target.value)} style={{ flex: "0 0 160px" }}>
                <option value="">Choose…</option>
                {types.filter((x) => x.is_active || x.id === d.retailer.partner_type_id)
                  .map((x) => <option key={x.id} value={x.id}>{x.name}{x.is_active ? "" : " (hidden)"}</option>)}
              </select>
              <button className="btn secondary" disabled={!ptype || ptype === d.retailer.partner_type_id}
                onClick={() => act("Partner type", () => post("/partner-type", { partner_type_id: ptype }, "PUT"))}>Change type</button>
            </>
          )}
        </div>
        {["APPROVED", "PENDING"].includes(d.stats.approval_status) && (
          <div className={`banner ${d.stats.approval_status === "APPROVED" ? "info" : "warn"}`}>
            Go live is <b>{d.stats.approval_status === "APPROVED" ? "ON" : "OFF"}</b>
            {d.stats.approval_status === "APPROVED" ? ": the shop is online." : ": the shop is not online."}
            {isSuper && (
              <div style={{ marginTop: 8 }}>
                {d.stats.approval_status === "APPROVED"
                  ? <button className="btn secondary" onClick={() => confirm("Switch Go live OFF? The shop is hidden at once; nothing is deleted.")
                      && act("Go live OFF", () => post("/go-live", { live: false }))}>Switch Go live OFF</button>
                  : <button className="btn" onClick={() => confirm("Switch Go live ON? The shop goes online now (free trial starts the first time).")
                      && act("Go live ON", () => post("/go-live", { live: true }))}>Switch Go live ON</button>}
              </div>
            )}
          </div>
        )}
        <div className="stats">
          <div className="stat"><div className="num">{d.stats.active_products}</div><div className="lbl">Products online</div></div>
          <div className="stat"><div className="num">{d.stats.customers}</div><div className="lbl">Customers</div></div>
          <div className="stat"><div className="num">{d.stats.rating_count ? d.stats.rating_avg.toFixed(1) : "—"}</div><div className="lbl">Rating ({d.stats.rating_count})</div></div>
          <div className="stat"><div className="num">{d.stats.bookings.PURCHASED ?? 0} / {Object.values(d.stats.bookings).reduce((a, b) => a + b, 0)}</div><div className="lbl">Bookings bought / all</div></div>
        </div>
        <div>
          <span className="plan-pill">{s.plan_code ?? "—"}</span>
          <span className={`status-pill ${s.status === "EXPIRED" || !s.status ? "bad" : ""}`}>{s.status ?? "NO PLAN"}</span>
          {s.billing_cycle && <span className="muted"> · {s.billing_cycle}</span>}
        </div>
        <table className="kv">
          <tbody>
            <tr><td>Trial ends</td><td>{dt(s.trial_ends_at)}</td></tr>
            <tr><td>Current period ends</td><td>{dt(s.current_period_end)}</td></tr>
            <tr><td>Grace ends</td><td>{dt(s.grace_ends_at)} ({d.grace_days} days)</td></tr>
            <tr><td>Next paid period</td><td>{s.next_period ? `${s.next_period.plan_code} ${dt(s.next_period.period_start)} → ${dt(s.next_period.period_end)}` : "—"}</td></tr>
            <tr><td>Price override</td><td>{d.price_override_paise != null ? `${rupees(d.price_override_paise)} — ${d.price_override_reason}` : "—"}</td></tr>
          </tbody>
        </table>
      </div>

      {msg && <div className={msg.ok ? "success" : "banner warn"}>{msg.text}</div>}

      <div className="card stack">
        <h2>Record payment (UPI / cash)</h2>
        <div className="row">
          <select aria-label="Plan" value={pay.plan_code} onChange={(e) => setPay({ ...pay, plan_code: e.target.value })}>{PLANS.map((p) => <option key={p}>{p}</option>)}</select>
          <select aria-label="Billing cycle" value={pay.billing_cycle} onChange={(e) => setPay({ ...pay, billing_cycle: e.target.value })}>{CYCLES.map((c) => <option key={c}>{c}</option>)}</select>
        </div>
        <div className="row">
          <input type="text" aria-label="UTR / receipt no." placeholder="UTR / receipt no." value={pay.reference} onChange={(e) => setPay({ ...pay, reference: e.target.value })} />
          <input type="text" inputMode="decimal" aria-label="Amount in rupees" placeholder="Amount ₹ (blank = plan price)" value={pay.amount} onChange={(e) => setPay({ ...pay, amount: e.target.value })} />
        </div>
        <button className="btn" disabled={pay.reference.trim().length < 2} onClick={() => act("Payment", () => post("/payments", {
          plan_code: pay.plan_code, billing_cycle: pay.billing_cycle, reference: pay.reference.trim(),
          amount_paise: pay.amount.trim() ? toPaise(pay.amount) : null,
        }))}>Mark paid</button>
        <div className="note">If the Partner is in a trial or a paid period, the new period starts when the current one ends.</div>
      </div>

      <div className="card stack">
        <h2>Extend grace period</h2>
        <div className="row">
          <input type="text" inputMode="numeric" aria-label="Extra grace days" value={graceDays} onChange={(e) => setGraceDays(e.target.value)} />
          <button className="btn" onClick={() => act("Grace", () => post("/grace", { extra_days: Number(graceDays) }))}>+ days</button>
        </div>
      </div>

      {!isSuper && <div className="banner">{VIEW_ONLY_NOTE} (plan, price override, offers)</div>}
      <fieldset className="plain stack" disabled={!isSuper}>
        <div className="card stack">
          <h2>Change plan now <span className="note">(SUPER_ADMIN)</span></h2>
          <div className="row">
            <select aria-label="New plan" value={planNow} onChange={(e) => setPlanNow(e.target.value)}>{PLANS.map((p) => <option key={p}>{p}</option>)}</select>
            <button className="btn" onClick={() => confirm(`Change plan to ${planNow} immediately?`) && act("Plan", () => post("/plan", { plan_code: planNow }))}>Change now</button>
          </div>
        </div>

        <div className="card stack">
          <h2>Price override <span className="note">(SUPER_ADMIN)</span></h2>
          <div className="row">
            <input type="text" inputMode="decimal" aria-label="Override price in rupees" placeholder="₹ (blank = remove)" value={ov.amount} onChange={(e) => setOv({ ...ov, amount: e.target.value })} />
            <input type="text" aria-label="Override reason" placeholder="Reason" value={ov.reason} onChange={(e) => setOv({ ...ov, reason: e.target.value })} />
          </div>
          <button className="btn secondary" disabled={ov.reason.trim().length < 3} onClick={() => act("Override", () => post("/price-override", {
            amount_paise: ov.amount.trim() ? toPaise(ov.amount) : null, reason: ov.reason.trim(),
          }, "PUT"))}>Save override</button>
        </div>

        <div className="card stack">
          <h2>Offers <span className="note">(SUPER_ADMIN)</span></h2>
          {d.offers.map((o) => (
            <div key={o.id} className={`prow ${o.revoked_at ? "muted-row" : ""}`}>
              <div className="info">
                <b>{o.offer_type === "PERCENT" ? `${o.value}% off` : o.offer_type === "FIXED_DISCOUNT" ? `${rupees(o.value)} off` : `Price ${rupees(o.value)}`}</b>
                {" "}· {o.plan_code ?? "any plan"} · {o.billing_cycle ?? "any cycle"}
                <div className="note">{dt(o.valid_from)} → {dt(o.valid_until)} · {o.reason}{o.revoked_at && " · REVOKED"}</div>
              </div>
              {!o.revoked_at && <button className="small-btn danger" onClick={() => act("Revoke", () => api(`/admin/retailers/${id}/offers/${o.id}`, { method: "DELETE" }))}>Revoke</button>}
            </div>
          ))}
          <div className="row">
            <select aria-label="Offer type" value={offer.offer_type} onChange={(e) => setOffer({ ...offer, offer_type: e.target.value })}>
              <option value="PERCENT">% off</option><option value="FIXED_DISCOUNT">₹ off</option><option value="CUSTOM_PRICE">Custom price ₹</option>
            </select>
            <input type="text" inputMode="decimal" aria-label="Offer value" placeholder={offer.offer_type === "PERCENT" ? "Percent" : "₹"} value={offer.value} onChange={(e) => setOffer({ ...offer, value: e.target.value })} />
          </div>
          <div className="row">
            <select aria-label="Offer plan" value={offer.plan_code} onChange={(e) => setOffer({ ...offer, plan_code: e.target.value })}><option value="">Any plan</option>{PLANS.map((p) => <option key={p}>{p}</option>)}</select>
            <select aria-label="Offer billing cycle" value={offer.billing_cycle} onChange={(e) => setOffer({ ...offer, billing_cycle: e.target.value })}><option value="">Any cycle</option>{CYCLES.map((c) => <option key={c}>{c}</option>)}</select>
          </div>
          <div className="row">
            <label className="mini">From<input type="date" value={offer.from} onChange={(e) => setOffer({ ...offer, from: e.target.value })} /></label>
            <label className="mini">Until<input type="date" value={offer.until} onChange={(e) => setOffer({ ...offer, until: e.target.value })} /></label>
          </div>
          <input type="text" aria-label="Offer reason" placeholder="Reason" value={offer.reason} onChange={(e) => setOffer({ ...offer, reason: e.target.value })} />
          <button className="btn secondary" disabled={!offer.value || !offer.from || !offer.until || offer.reason.trim().length < 3}
            onClick={() => act("Offer", () => post("/offers", {
              offer_type: offer.offer_type,
              value: offer.offer_type === "PERCENT" ? Number(offer.value) : toPaise(offer.value),
              plan_code: offer.plan_code || null, billing_cycle: offer.billing_cycle || null,
              // dates are IST calendar days
              valid_from: `${offer.from}T00:00:00+05:30`, valid_until: `${offer.until}T23:59:59+05:30`, reason: offer.reason.trim(),
            }))}>Create offer</button>
        </div>

      </fieldset>

      <div className="card stack">
        <h2>Payments</h2>
        {s.payments.length === 0 && <div className="muted">None yet</div>}
        {s.payments.map((p) => (
          <div key={p.id} className="prow">
            <div className="info">{p.plan_code} · {p.billing_cycle} · {p.gateway}{p.reference && ` (${p.reference})`}
              <div className="note">{dt(p.period_start)} → {dt(p.period_end)}</div></div>
            <b>{rupees(p.amount_paise)}</b>
          </div>
        ))}
      </div>

      <div className="card stack">
        <h2>Audit log</h2>
        {d.audit.map((a) => (
          <div key={a.id} className="audit">
            <b>{a.action}</b> · {dt(a.created_at)} · {a.admin_phone}
            <pre>{JSON.stringify({ old: a.old_value, new: a.new_value })}</pre>
          </div>
        ))}
      </div>
    </main>
  );
}

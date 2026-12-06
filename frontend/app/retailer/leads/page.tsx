"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { PageLoading } from "@/components/LoadError";
import PlanLocked from "@/components/PlanLocked";
import RetailerNav from "@/components/RetailerNav";
import { api, ApiError } from "@/lib/api";
import { fill } from "@/lib/bookings";
import { errorKey } from "@/lib/errors";
import { useI18n } from "@/lib/i18n";
import { intlLocale, type MessageKey } from "@/lib/messages";
import { useMyShop } from "@/lib/retailer";

type LeadStatus = "NEW" | "CONTACTED" | "CONVERTED" | "DISMISSED";
type Lead = {
  id: string;
  name: string | null;
  phone: string;
  whatsapp_url: string | null;
  score: number;
  status: LeadStatus;
  details: {
    product_views: number; favourite: boolean; whatsapp_clicks: number; call_clicks: number; visit_days: number;
    top_product: { name: string; views: number } | null;
  };
  last_activity_at: string | null;
};
type Leads = { hot_score: number; window_days: number; items: Lead[] };
const STATUSES: LeadStatus[] = ["NEW", "CONTACTED", "CONVERTED", "DISMISSED"];
/** "+919100000005" -> "+91 91000 00005" (easier to read and dial by hand). */
const showPhone = (p: string) => (/^\+91\d{10}$/.test(p) ? `+91 ${p.slice(3, 8)} ${p.slice(8)}` : p);

/** Leads, step 11 stage 1 (SPEC 4.10): customers who showed interest and agreed that shops may contact them. */
export default function LeadsPage() {
  const { t, lang } = useI18n();
  const { shop, failed: shopFailed } = useMyShop();
  const [data, setData] = useState<Leads | null>(null);
  const [locked, setLocked] = useState(false);
  const [failed, setFailed] = useState(false);
  const [hidden, setHidden] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const load = useCallback(async (dismissed: boolean) => {
    try {
      setData(await api<Leads>(`/retailers/me/leads${dismissed ? "?dismissed=true" : ""}`));
    } catch (e) {
      if (e instanceof ApiError && e.code === "plan_feature_missing") setLocked(true);
      else setFailed(true);
    }
  }, []);

  useEffect(() => { if (shop?.plan_code) load(hidden); }, [shop, hidden, load]);

  async function setStatus(lead: Lead, status: LeadStatus) {
    setBusy(lead.id);
    setMsg(null);
    try {
      await api(`/retailers/me/leads/${lead.id}`, { method: "PATCH", body: JSON.stringify({ status }) });
      await load(hidden);
    } catch (e) {
      setMsg(t(errorKey(e)));
    } finally {
      setBusy(null);
    }
  }

  if (shop && !shop.plan_code) return <PlanLocked />;
  if (locked) {
    return (
      <main className="stack">
        <RetailerNav />
        <h1>{t("ld_title")}</h1>
        <div className="card stack">
          <div>{t("ld_upgrade")}</div>
          <Link className="btn" href="/retailer/plan">{t("p_seePlans")}</Link>
        </div>
      </main>
    );
  }
  if (!shop || !data) return <PageLoading failed={failed || shopFailed} nav />;

  const date = (iso: string) => new Date(iso).toLocaleDateString(intlLocale(lang), { day: "numeric", month: "short" });
  const reasons = (l: Lead) => {
    const d = l.details;
    const out: string[] = [];
    if (d.top_product) out.push(fill(t("ld_viewed"), { product: d.top_product.name, n: d.top_product.views }));
    if (d.product_views > (d.top_product?.views ?? 0)) out.push(fill(t("ld_views"), { n: d.product_views }));
    if (d.favourite) out.push(t("ld_fav"));
    if (d.whatsapp_clicks) out.push(fill(t("ld_wa"), { n: d.whatsapp_clicks }));
    if (d.call_clicks) out.push(fill(t("ld_call"), { n: d.call_clicks }));
    if (d.visit_days > 1) out.push(fill(t("ld_days"), { n: d.visit_days }));
    return out;
  };

  return (
    <main className="stack">
      <RetailerNav />
      <h1>{t("ld_title")}</h1>
      <p className="muted" style={{ margin: 0 }}>{fill(t("ld_intro"), { days: data.window_days, score: data.hot_score })}</p>
      <button className="linkbtn" style={{ color: "var(--brand)", alignSelf: "flex-start", padding: 0 }}
        onClick={() => { setData(null); setHidden(!hidden); }}>
        {hidden ? t("ld_backToLeads") : t("ld_showHidden")}
      </button>
      {msg && <div className="error" role="alert">{msg}</div>}
      {data.items.length === 0 ? (
        <div className="card muted">{hidden ? t("ld_noHidden") : t("ld_empty")}</div>
      ) : (
        <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {data.items.map((l) => (
            <li key={l.id} className="card stack ld-card">
              <div className="ld-head">
                <strong className="ld-name">{l.name || t("ld_noName")}</strong>
                <span className={`status ld-${l.status}`}>{t(`ld_status_${l.status}` as MessageKey)}</span>
                <span className="ld-score" aria-label={fill(t("ld_score"), { n: l.score })}>🔥 {l.score}</span>
              </div>
              <div className="muted">{showPhone(l.phone)}</div>
              <ul className="ld-reasons">
                {reasons(l).map((r) => <li key={r}>{r}</li>)}
              </ul>
              {l.last_activity_at && <div className="note">{fill(t("ld_lastActive"), { date: date(l.last_activity_at) })}</div>}
              <div className="row">
                {l.whatsapp_url && <a className="btn wa small" href={l.whatsapp_url} target="_blank" rel="noopener noreferrer">💬 WhatsApp</a>}
                <a className="btn secondary small" href={`tel:${l.phone}`}>📞 {t("ld_callBtn")}</a>
              </div>
              <label className="stack" style={{ gap: 4 }}>
                <span className="note">{t("ld_statusLabel")}</span>
                <select value={l.status} disabled={busy === l.id} onChange={(e) => setStatus(l, e.target.value as LeadStatus)}>
                  {STATUSES.map((s) => <option key={s} value={s}>{t(`ld_status_${s}` as MessageKey)}</option>)}
                </select>
              </label>
            </li>
          ))}
        </ul>
      )}
      <p className="note">{t("ld_privacy")}</p>
    </main>
  );
}

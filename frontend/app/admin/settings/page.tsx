"use client";

import { useEffect, useState } from "react";
import AdminNav from "@/components/AdminNav";
import AdminPartnerTypes from "@/components/AdminPartnerTypes";
import { api } from "@/lib/api";
import { rememberLogo } from "@/lib/brand";
import { adminError, useAdminGate, useIsSuperAdmin, VIEW_ONLY_NOTE } from "@/lib/admin";

type Settings = {
  trial: { enabled: boolean; duration_value: number; duration_unit: "days" | "months"; plan_code: string };
  grace_days_default: { days: number };
  gst: { rate_bps: number; inclusive: boolean };
  brand: { logo: string };
  grievance: { name: string; email: string; phone: string };
  support: { whatsapp: string; phone: string };
  company: { name: string; address: string; email: string; city: string };
};

/** Logos in public/logos/ (keep in sync with settings_service.LOGOS). */
const LOGOS = [
  { code: "gadgets", label: "Gadgets (headphones, phone, watch, shoe)" },
  { code: "fashion", label: "Fashion + gadgets (t-shirt, hoodie, jeans, phone, watch, shoe)" },
];

export default function AdminSettings() {
  const ok = useAdminGate();
  const isSuper = useIsSuperAdmin(ok);
  const [s, setS] = useState<Settings | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => { if (ok) api<Settings>("/admin/settings").then(setS); }, [ok]);

  async function save(key: keyof Settings) {
    try {
      await api(`/admin/settings/${key}`, { method: "PUT", body: JSON.stringify(s![key]) });
      setMsg({ ok: true, text: `${key} saved` });
      if (key === "brand") rememberLogo(`/logos/${s!.brand.logo}.webp`);
    } catch (e) { setMsg({ ok: false, text: adminError(e) }); }
  }

  if (!ok || !s) return <main><div className="card">Loading…</div></main>;
  return (
    <main className="stack wide">
      <AdminNav />
      <h1>Settings</h1>
      {msg && <div className={msg.ok ? "success" : "banner warn"}>{msg.text}</div>}
      {!isSuper && <div className="banner">{VIEW_ONLY_NOTE}</div>}
      <AdminPartnerTypes isSuper={isSuper} />
      <fieldset className="plain stack" disabled={!isSuper}>
        <div className="card stack">
          <h2>Logo (dashboard watermark)</h2>
          <div className="logo-pick">
            {LOGOS.map((l) => (
              <label key={l.code} className={`logo-opt ${s.brand.logo === l.code ? "on" : ""}`}>
                <input type="radio" name="logo" value={l.code} checked={s.brand.logo === l.code}
                  onChange={() => setS({ ...s, brand: { logo: l.code } })} />
                { }
                <img src={`/logos/${l.code}.webp`} alt={l.label} />
                <span className="note">{l.label}</span>
              </label>
            ))}
          </div>
          <button className="btn" onClick={() => save("brand")}>Save logo</button>
        </div>
        <div className="card stack">
          <h2>Free trial (new shops)</h2>
          <label className="check"><input type="checkbox" checked={s.trial.enabled} onChange={(e) => setS({ ...s, trial: { ...s.trial, enabled: e.target.checked } })} /> Enabled</label>
          <div className="row">
            <label className="mini">Duration<input type="text" inputMode="numeric" value={s.trial.duration_value}
              onChange={(e) => setS({ ...s, trial: { ...s.trial, duration_value: Number(e.target.value) || 0 } })} /></label>
            <label className="mini">Unit<select value={s.trial.duration_unit} onChange={(e) => setS({ ...s, trial: { ...s.trial, duration_unit: e.target.value as "days" | "months" } })}>
              <option>days</option><option>months</option></select></label>
            <label className="mini">Plan<select value={s.trial.plan_code} onChange={(e) => setS({ ...s, trial: { ...s.trial, plan_code: e.target.value } })}>
              <option>BASIC</option><option>PRO</option><option>PREMIUM</option></select></label>
          </div>
          <button className="btn" onClick={() => save("trial")}>Save trial</button>
        </div>
        <div className="card stack">
          <h2>Default grace period</h2>
          <label className="mini">Days<input type="text" inputMode="numeric" value={s.grace_days_default.days}
            onChange={(e) => setS({ ...s, grace_days_default: { days: Number(e.target.value) || 0 } })} /></label>
          <button className="btn" onClick={() => save("grace_days_default")}>Save grace</button>
        </div>
        <div className="card stack">
          <h2>GST</h2>
          <div className="row">
            <label className="mini">Rate %<input type="text" inputMode="decimal" value={s.gst.rate_bps / 100}
              onChange={(e) => setS({ ...s, gst: { ...s.gst, rate_bps: Math.round(Number(e.target.value) * 100) || 0 } })} /></label>
            <label className="check" style={{ alignSelf: "end" }}><input type="checkbox" checked={s.gst.inclusive}
              onChange={(e) => setS({ ...s, gst: { ...s.gst, inclusive: e.target.checked } })} /> Prices include GST</label>
          </div>
          <button className="btn" onClick={() => save("gst")}>Save GST</button>
        </div>
        <div className="card stack">
          <h2>Grievance Officer (privacy page)</h2>
          <div className="note">DPDP Act 2023: the person customers contact about their data. Shown on /privacy.
            Fill this before launch (owner / lawyer).</div>
          {(["name", "email", "phone"] as const).map((f) => (
            <label key={f} className="mini">{f === "name" ? "Name" : f === "email" ? "Email" : "Phone"}
              <input type={f === "email" ? "email" : f === "phone" ? "tel" : "text"} value={s.grievance[f]}
                onChange={(e) => setS({ ...s, grievance: { ...s.grievance, [f]: e.target.value } })} /></label>
          ))}
          <button className="btn" onClick={() => save("grievance")}>Save grievance officer</button>
        </div>
        <div className="card stack">
          <h2>Customer support</h2>
          <div className="note">Shown to a customer who starts deleting their account: &quot;Is something wrong? Talk to us
            first&quot;. Leave empty to hide the buttons.</div>
          <label className="mini">WhatsApp number<input type="tel" value={s.support.whatsapp}
            onChange={(e) => setS({ ...s, support: { ...s.support, whatsapp: e.target.value } })} /></label>
          <label className="mini">Phone number<input type="tel" value={s.support.phone}
            onChange={(e) => setS({ ...s, support: { ...s.support, phone: e.target.value } })} /></label>
          <button className="btn" onClick={() => save("support")}>Save customer support</button>
        </div>
        <div className="card stack">
          <h2>Company details (About &amp; Terms)</h2>
          <div className="note">Legal company name and address are shown on /about and /terms; the city is used for
            &quot;courts at …&quot;. Fill this before launch (owner / lawyer).</div>
          {(["name", "address", "email", "city"] as const).map((f) => (
            <label key={f} className="mini">{{ name: "Company name", address: "Registered address", email: "Email", city: "Court city" }[f]}
              <input type={f === "email" ? "email" : "text"} value={s.company[f]}
                onChange={(e) => setS({ ...s, company: { ...s.company, [f]: e.target.value } })} /></label>
          ))}
          <button className="btn" onClick={() => save("company")}>Save company details</button>
        </div>
      </fieldset>
    </main>
  );
}

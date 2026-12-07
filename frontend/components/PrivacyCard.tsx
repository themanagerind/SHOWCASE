"use client";

import Link from "next/link";
import { useState } from "react";
import { api, clearTokens, rupees } from "@/lib/api";
import { fill } from "@/lib/bookings";
import { errorKey } from "@/lib/errors";
import { useI18n } from "@/lib/i18n";

type Preview = { points_paise: number; open_bookings: number; restore_until: string };
type Legal = { support_whatsapp_url: string | null; support_phone: string | null };

/** DPDP Act 2023 (audit P6-01): download my data, delete my account (120 days to undo by logging in again).
 * Owner request 2026-12-07: lives on its own page (Profile -> Account & privacy); deleting is a small link and
 * first offers to talk to SHOWCASE. Two honest steps, nothing hidden (DPDP s.6(4), CCPA dark-pattern rules). */
export default function PrivacyCard() {
  const { t } = useI18n();
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [legal, setLegal] = useState<Legal | null>(null);
  const [step, setStep] = useState<"idle" | "stop" | "confirm">("idle");
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);

  async function download() {
    setBusy(true);
    setMsg(null);
    try {
      const data = await api<unknown>("/customers/me/export");
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `showcase-my-data-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(url);
      setMsg({ ok: true, text: t("pv_downloaded") });
    } catch (e) {
      setMsg({ ok: false, text: t(errorKey(e)) });
    } finally {
      setBusy(false);
    }
  }

  async function startDelete() {
    setMsg(null);
    try {
      const [p, l] = await Promise.all([api<Preview>("/customers/me/deletion"), api<Legal>("/legal").catch(() => null)]);
      setPreview(p);
      setLegal(l);
      setStep("stop");
    } catch (e) {
      setMsg({ ok: false, text: t(errorKey(e)) });
    }
  }

  async function confirmDelete() {
    setBusy(true);
    try {
      await api("/customers/me/delete", { method: "POST", body: JSON.stringify({ confirm: "DELETE" }) });
      clearTokens();
      alert(t("pv_deleted"));
      location.href = "/";
    } catch (e) {
      setMsg({ ok: false, text: t(errorKey(e)) });
      setBusy(false);
    }
  }

  const keep = () => { setStep("idle"); setTyped(""); };

  return (
    <section className="card stack" aria-labelledby="pv-title">
      <h2 id="pv-title">{t("pv_title")}</h2>
      <button type="button" className="btn secondary" onClick={download} disabled={busy}>{t("pv_download")}</button>
      <div><Link className="note" href="/privacy">{t("pv_privacy")}</Link></div>
      {step === "idle" && (
        <button type="button" className="linkish" onClick={startDelete} disabled={busy}>{t("pv_delete")}</button>
      )}
      {step !== "idle" && preview && (
        <div className="banner warn stack">
          {step === "stop" ? (
            <>
              <div><b>{t("pv_stopTitle")}</b></div>
              <div>{t("pv_stopHelp")}</div>
              {legal?.support_whatsapp_url && (
                <a className="btn" href={legal.support_whatsapp_url} target="_blank" rel="noopener noreferrer">{t("pv_whatsapp")}</a>
              )}
              {legal?.support_phone && (
                <a className="btn secondary" href={`tel:${legal.support_phone.replace(/[ -]/g, "")}`}>{t("pv_call")}</a>
              )}
              {preview.points_paise > 0 && <div>{fill(t("pv_points"), { points: rupees(preview.points_paise) })}</div>}
              {preview.open_bookings > 0 && <div>{fill(t("pv_bookings"), { n: preview.open_bookings })}</div>}
              <div>{t("pv_deleteInfo")}</div>
              <button type="button" className="btn secondary" onClick={keep}>{t("pv_keep")}</button>
              <button type="button" className="linkish" onClick={() => setStep("confirm")}>{t("pv_continue")}</button>
            </>
          ) : (
            <>
              <div><b>{t("pv_delete")}</b></div>
              <div><b>{fill(t("pv_until"), { date: preview.restore_until })}</b></div>
              <label htmlFor="pv-type">{t("pv_type")}</label>
              <input id="pv-type" type="text" value={typed} autoComplete="off" onChange={(e) => setTyped(e.target.value)} />
              <button type="button" className="btn danger" disabled={busy || typed.trim() !== "DELETE"} onClick={confirmDelete}>
                {t("pv_confirm")}
              </button>
              <button type="button" className="btn secondary" onClick={keep}>{t("pv_keep")}</button>
            </>
          )}
        </div>
      )}
      {msg && <div className={msg.ok ? "banner ok" : "error"} role="status">{msg.text}</div>}
    </section>
  );
}

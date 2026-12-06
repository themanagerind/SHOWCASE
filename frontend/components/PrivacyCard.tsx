"use client";

import Link from "next/link";
import { useState } from "react";
import { api, clearTokens, rupees } from "@/lib/api";
import { fill } from "@/lib/bookings";
import { errorKey } from "@/lib/errors";
import { useI18n } from "@/lib/i18n";

type Preview = { points_paise: number; open_bookings: number; restore_until: string };

/** DPDP Act 2023 (audit P6-01): download my data, delete my account (120 days to undo by logging in again). */
export default function PrivacyCard() {
  const { t } = useI18n();
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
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
      setPreview(await api<Preview>("/customers/me/deletion"));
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

  return (
    <section className="card stack" aria-labelledby="pv-title">
      <h2 id="pv-title">{t("pv_title")}</h2>
      <button type="button" className="btn secondary" onClick={download} disabled={busy}>{t("pv_download")}</button>
      <Link className="note" href="/privacy">{t("pv_privacy")}</Link>
      {!preview ? (
        <button type="button" className="btn secondary danger-outline" onClick={startDelete} disabled={busy}>
          {t("pv_delete")}
        </button>
      ) : (
        <div className="banner warn stack">
          <div><b>{t("pv_delete")}</b></div>
          <div>{t("pv_deleteInfo")}</div>
          {preview.points_paise > 0 && <div>{fill(t("pv_points"), { points: rupees(preview.points_paise) })}</div>}
          {preview.open_bookings > 0 && <div>{fill(t("pv_bookings"), { n: preview.open_bookings })}</div>}
          <div><b>{fill(t("pv_until"), { date: preview.restore_until })}</b></div>
          <label htmlFor="pv-type">{t("pv_type")}</label>
          <input id="pv-type" type="text" value={typed} autoComplete="off" onChange={(e) => setTyped(e.target.value)} />
          <button type="button" className="btn danger" disabled={busy || typed.trim() !== "DELETE"} onClick={confirmDelete}>
            {t("pv_confirm")}
          </button>
        </div>
      )}
      {msg && <div className={msg.ok ? "banner ok" : "error"} role="status">{msg.text}</div>}
    </section>
  );
}

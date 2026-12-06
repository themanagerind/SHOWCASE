"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { fill } from "@/lib/bookings";
import { errorKey } from "@/lib/errors";
import { useI18n } from "@/lib/i18n";
import { fmtDate } from "@/lib/retailer";

/** DPDP (audit P6-01): a shop cannot delete itself; it asks the SHOWCASE team (owner decision 2026-12-06). */
export default function ShopDeletionRequest({ requestedAt, onChange }: { requestedAt: string | null; onChange: () => void }) {
  const { t, lang } = useI18n();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function send(method: "POST" | "DELETE") {
    if (method === "POST" && !confirm(t("r_delReqConfirm"))) return;
    setBusy(true);
    setErr(null);
    try {
      await api("/retailers/me/deletion-request", { method });
      onChange();
    } catch (e) {
      setErr(t(errorKey(e)));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card stack" aria-labelledby="sdr-title">
      <h2 id="sdr-title">{t("r_delReq")}</h2>
      {requestedAt ? (
        <>
          <div className="banner warn">{fill(t("r_delReqSent"), { date: fmtDate(requestedAt, lang) })}</div>
          <button type="button" className="btn secondary" disabled={busy} onClick={() => send("DELETE")}>{t("r_delReqCancel")}</button>
        </>
      ) : (
        <>
          <div className="note">{t("r_delReqInfo")}</div>
          <button type="button" className="btn secondary danger-outline" disabled={busy} onClick={() => send("POST")}>{t("r_delReq")}</button>
        </>
      )}
      {err && <div className="error" role="status">{err}</div>}
    </section>
  );
}

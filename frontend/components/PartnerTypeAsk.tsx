"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { errorKey } from "@/lib/errors";
import { useI18n } from "@/lib/i18n";
import PartnerTypeSelect from "@/components/PartnerTypeSelect";

/** Shops from before 2026-12-08 have no Partner type yet: the dashboard asks once (SPEC 3). */
export default function PartnerTypeAsk({ onSaved }: { onSaved: () => void }) {
  const { t } = useI18n();
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      await api("/retailers/me", { method: "PATCH", body: JSON.stringify({ partner_type_id: value }) });
      onSaved();
    } catch (e2) {
      setErr(t(errorKey(e2)));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card stack" onSubmit={save}>
      <h2>{t("pt_askTitle")}</h2>
      <div className="note">{t("pt_askNote")}</div>
      <PartnerTypeSelect value={value} onChange={setValue} />
      {err && <div className="error">{err}</div>}
      <button className="btn" disabled={busy || !value}>{t("pt_save")}</button>
    </form>
  );
}

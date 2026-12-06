"use client";

import { useState } from "react";
import PhotoPicker from "@/components/PhotoPicker";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { errorKey } from "@/lib/retailer";

/** Shop photos on the retailer dashboard: every change is saved straight away. */
export default function ShopPhotos({ initial, max }: { initial: string[]; max: number }) {
  const { t } = useI18n();
  const [photos, setPhotos] = useState(initial);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  async function save(next: string[]) {
    const before = photos;
    setPhotos(next);
    try {
      await api("/retailers/me", { method: "PATCH", body: JSON.stringify({ photos: next }) });
      setMsg({ ok: true, text: t("ph_saved") });
    } catch (e) {
      setPhotos(before);
      setMsg({ ok: false, text: t(errorKey(e)) });
    }
  }

  return (
    <div className="card stack">
      <h2 style={{ margin: 0 }}>{t("ph_shopTitle")}</h2>
      <div className="note">{t("ph_shopHelp")}</div>
      <PhotoPicker value={photos} onChange={save} max={max} />
      {msg && <div className={msg.ok ? "success" : "error"} role="status">{msg.text}</div>}
    </div>
  );
}

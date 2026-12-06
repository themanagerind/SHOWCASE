"use client";

import { useRef, useState } from "react";
import { photoSrc } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { compressImage } from "@/lib/market";
import { errorKey, uploadShopPhoto } from "@/lib/retailer";

/** Retailer photos (SPEC 4.2a): shrunk on the phone, re-encoded by the server; at most `max` (from the plan). */
export default function PhotoPicker({ value, onChange, max }: { value: string[]; onChange: (urls: string[]) => void; max: number }) {
  const { t } = useI18n();
  const fileRef = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function add(files: FileList | null) {
    if (!files?.length) return;
    setErr(null);
    setBusy(true);
    let urls = value;
    try {
      for (const f of Array.from(files).slice(0, Math.max(0, max - value.length))) {
        let blob: Blob;
        try {
          blob = await compressImage(f);
        } catch {
          setErr(t("mk_photoError"));
          break;
        }
        urls = [...urls, await uploadShopPhoto(blob)];
        onChange(urls);
      }
    } catch (e) {
      setErr(t(errorKey(e)));
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  return (
    <div>
      <div style={{ fontWeight: 600, marginBottom: 6 }}>
        📷 {t("ph_title")} <span className="muted" style={{ fontWeight: 400 }}>({value.length}/{max})</span>
      </div>
      <div className="mk-photos">
        {value.map((u, i) => (
          <div className="mk-photo" key={u}>
            <img src={photoSrc(u) ?? undefined} alt={`${i + 1}`} />
            {i === 0 && <span className="ph-main">{t("ph_main")}</span>}
            <button type="button" aria-label={t("mk_removePhoto")} onClick={() => onChange(value.filter((x) => x !== u))}>×</button>
          </div>
        ))}
        {value.length < max && (
          <>
            <button type="button" className="mk-add" disabled={busy} onClick={() => fileRef.current?.click()}>
              {busy ? t("mk_uploading") : `+ ${t("mk_addPhoto")}`}
            </button>
            <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp" multiple hidden tabIndex={-1}
              aria-hidden disabled={busy} onChange={(e) => add(e.target.files)} />
          </>
        )}
      </div>
      {value.length >= max && <div className="note">{t("ph_limit").replace("{n}", String(max))}</div>}
      {err && <div className="error">{err}</div>}
    </div>
  );
}

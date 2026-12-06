"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import ListingCard from "@/components/ListingCard";
import { PageLoading } from "@/components/LoadError";
import { api, isLoggedIn } from "@/lib/api";
import { errorKey } from "@/lib/errors";
import { useI18n } from "@/lib/i18n";
import { type ListingCard as Card, type MarketMe, mediaUrl, uploadPhoto } from "@/lib/market";

export default function MyListingsPage() {
  const { t } = useI18n();
  const router = useRouter();
  const [me, setMe] = useState<MarketMe | null>(null);
  const [items, setItems] = useState<Card[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!isLoggedIn()) {
      router.replace(`/login?next=${encodeURIComponent("/market/mine")}`);
      return;
    }
    Promise.all([api<MarketMe>("/market/me"), api<Card[]>("/market/me/listings")])
      .then(([m, l]) => { setMe(m); setItems(l); }, () => setFailed(true));
  }, [router]);

  async function setAvatar(file: File | null) {
    setBusy(true);
    setMsg(null);
    try {
      const photo_id = file ? (await uploadPhoto(file, "AVATAR")).id : null;
      setMe(await api<MarketMe>("/market/me/avatar", { method: "PUT", body: JSON.stringify({ photo_id }) }));
    } catch (e) {
      setMsg(t(e instanceof Error && !("status" in e) ? "mk_photoError" : errorKey(e)));
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  if (!me || !items) return <PageLoading failed={failed} />;
  const avatar = mediaUrl(me.photo_url);
  return (
    <main className="stack">
      <h1>{t("mk_mine")}</h1>
      <div className="card stack">
        <div style={{ fontWeight: 600 }}>{t("mk_profilePhoto")}</div>
        <div className="fav" style={{ display: "flex", gap: 12, alignItems: "center" }}>
          {avatar ? <img className="mk-avatar" src={avatar} alt="" /> : <div className="mk-avatar" aria-hidden>👤</div>}
          <div className="row" style={{ flex: 1 }}>
            <button type="button" className="btn secondary" disabled={busy} onClick={() => fileRef.current?.click()}>
              {busy ? t("mk_uploading") : t("mk_changePhoto")}
            </button>
            <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp" hidden tabIndex={-1} aria-hidden
              disabled={busy} onChange={(e) => setAvatar(e.target.files?.[0] ?? null)} />
            {avatar && <button className="linkbtn" disabled={busy} onClick={() => setAvatar(null)}>{t("mk_removePhoto")}</button>}
          </div>
        </div>
        {msg && <div className="error" role="alert">{msg}</div>}
        <Link className="note" href={`/market/u/${me.customer_id}`}>{t("mk_viewProfile")} →</Link>
      </div>
      {me.is_shop_owner ? (
        <div className="card stack">
          <div>{t("mk_shopOwner")}</div>
          <Link className="btn secondary" href="/retailer">{t("mk_goToShop")}</Link>
        </div>
      ) : (
        <>
          <div className="note">{t("mk_limitInfo").replace("{n}", String(me.active_count))}</div>
          {me.active_count < me.max_active && <Link className="btn" href="/market/new">+ {t("mk_sell")}</Link>}
        </>
      )}
      {items.length === 0 ? (
        <div className="card muted">{t("mk_noneYet")}</div>
      ) : (
        <div className="mk-grid">{items.map((l) => <ListingCard key={l.id} l={l} showStatus />)}</div>
      )}
    </main>
  );
}

"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { PageLoading } from "@/components/LoadError";
import Avatar from "@/components/MarketAvatar";
import { api, ApiError, isLoggedIn } from "@/lib/api";
import { errorKey } from "@/lib/errors";
import { useI18n } from "@/lib/i18n";
import { catKey, condKey, getPosition, kmLabel, type Listing, mediaUrl, priceLabel, whatsappLink } from "@/lib/market";

export default function ListingPage() {
  const { t } = useI18n();
  const router = useRouter();
  const { id } = useParams<{ id: string }>();
  const [l, setL] = useState<Listing | null>(null);
  const [failed, setFailed] = useState(false);
  const [gone, setGone] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const load = useCallback(async (coords: { lat: number; lng: number } | null) => {
    const qs = coords ? `?lat=${coords.lat}&lng=${coords.lng}` : "";
    try {
      setL(await api<Listing>(`/market/listings/${id}${qs}`));
    } catch (e) {
      if (e instanceof ApiError && (e.status === 404 || e.status === 422)) setGone(true);
      else setFailed(true);
    }
  }, [id]);

  useEffect(() => {
    if (!isLoggedIn()) {
      router.replace(`/login?next=${encodeURIComponent(`/market/${id}`)}`);
      return;
    }
    load(null).then(() => getPosition(6000).then((p) => p && load(p)));
  }, [id, load, router]);

  async function act(path: "renew" | "sold" | "remove") {
    if (path === "remove" && !confirm(t("mk_removeConfirm"))) return;
    setBusy(true);
    setMsg(null);
    try {
      if (path === "remove") {
        await api(`/market/listings/${id}/remove`, { method: "POST" });
        router.replace("/market/mine");
        return;
      }
      setL(await api<Listing>(`/market/listings/${id}/${path}`, { method: "POST" }));
    } catch (e) {
      setMsg(t(errorKey(e)));
    } finally {
      setBusy(false);
    }
  }

  async function openWhatsApp() {
    if (!l) return;
    // Open the tab during the tap (pop-up blockers), then point it at WhatsApp once the number arrives.
    const w = window.open("", "_blank");
    setBusy(true);
    setMsg(null);
    try {
      const { number } = await api<{ number: string }>(`/market/listings/${id}/whatsapp`, { method: "POST" });
      const url = whatsappLink(number, l, t);
      if (w) { w.opener = null; w.location.href = url; } else window.location.href = url;
    } catch (e) {
      w?.close();
      setMsg(t(errorKey(e)));
    } finally {
      setBusy(false);
    }
  }

  if (gone) {
    return (
      <main className="card stack">
        <p>{t("mk_notFound")}</p>
        <Link className="btn secondary" href="/market">{t("mk_title")}</Link>
      </main>
    );
  }
  if (!l) return <PageLoading failed={failed} />;
  const km = kmLabel(l.distance_km, t);
  const date = (iso: string) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

  return (
    <main className="stack">
      <div className="mk-gallery" aria-label={t("mk_photos")}>
        {l.photo_urls.map((u, i) => <img key={u} src={mediaUrl(u) ?? ""} alt={`${l.title} ${i + 1}`} />)}
      </div>
      {!l.is_mine && l.status === "ACTIVE" && (l.show_whatsapp ? (
        <div className="stack">
          <button className="btn wa" disabled={busy} onClick={openWhatsApp}>💬 {t("mk_whatsapp")}</button>
          {msg && <div className="error" role="alert">{msg}</div>}
        </div>
      ) : (
        <div className="card note">{t("mk_noWhatsapp")}</div>
      ))}
      <div className="card stack">
        <div>
          <span className={`mk-price ${l.price_paise === 0 ? "free" : ""}`} style={{ fontSize: 22 }}>{priceLabel(l.price_paise, t)}</span>
          {l.is_mine && <> <span className={`mk-status ${l.status}`}>{t(`mk_status_${l.status}`)}</span></>}
        </div>
        <h1 style={{ margin: 0, textTransform: "none" }}>{l.title}</h1>
        <div className="muted">
          {t(catKey(l.category))} · {t(condKey(l.condition))}
        </div>
        <div className="muted">📍 <span className="cap">{[l.locality, l.city].filter(Boolean).join(", ")}</span>{km && ` · ${km}`}</div>
        {l.description && <p style={{ whiteSpace: "pre-wrap", margin: 0 }}>{l.description}</p>}
        {l.is_mine && <div className="note">{t("mk_expires").replace("{date}", date(l.expires_at))}</div>}
      </div>

      {l.is_mine ? (
        <div className="card stack">
          {l.status !== "SOLD" && <Link className="btn secondary" href={`/market/${l.id}/edit`}>{t("mk_edit")}</Link>}
          {l.status !== "SOLD" && <button className="btn secondary" disabled={busy} onClick={() => act("renew")}>{t("mk_renew")}</button>}
          {l.status === "ACTIVE" && <button className="btn" disabled={busy} onClick={() => act("sold")}>{t("mk_markSold")}</button>}
          <button className="linkbtn" disabled={busy} onClick={() => act("remove")}>{t("mk_remove")}</button>
          {msg && <div className="error" role="alert">{msg}</div>}
        </div>
      ) : (
        <>
          <Link className="card fav" href={`/market/u/${l.seller.id}`} style={{ textDecoration: "none", color: "var(--text)" }}>
            <Avatar name={l.seller.name} url={l.seller.photo_url} />
            <div className="info">
              <div className="muted">{t("mk_seller")}</div>
              <div style={{ fontWeight: 600 }}>{l.seller.name}</div>
              <div className="muted">{t("mk_memberSince").replace("{date}", date(l.seller.member_since))}</div>
            </div>
          </Link>
        </>
      )}
      <div className="card note mk-safety">🛡️ {t("mk_safety")}</div>
    </main>
  );
}

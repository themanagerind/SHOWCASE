"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { PageLoading } from "@/components/LoadError";
import { api, isLoggedIn } from "@/lib/api";
import { errorKey } from "@/lib/errors";
import { useI18n } from "@/lib/i18n";
import {
  catKey, condKey, CONDITIONS, getPosition, type Listing, MARKET_CATEGORIES, type MarketMe, MAX_PHOTOS, mediaUrl,
  uploadPhoto,
} from "@/lib/market";

type Photo = { id: string; src: string };
const idFromUrl = (u: string) => u.match(/media\/([0-9a-f-]{36})\.jpg/)?.[1] ?? "";

/** Sell a new item, or edit one (listingId). Location is asked only for a new listing and cannot be changed. */
export default function ListingForm({ listingId }: { listingId?: string }) {
  const { t } = useI18n();
  const router = useRouter();
  const editing = !!listingId;
  const here = editing ? `/market/${listingId}/edit` : "/market/new";
  const [me, setMe] = useState<MarketMe | null>(null);
  const [failed, setFailed] = useState(false);
  const [ready, setReady] = useState(false);
  const [form, setForm] = useState({ title: "", description: "", category: "", condition: "GOOD", price: "", locality: "" });
  const [photos, setPhotos] = useState<Photo[]>([]);
  const [showWa, setShowWa] = useState(true); // "Chat on WhatsApp" button with my login number (default on)
  const [coords, setCoords] = useState<{ lat: number; lng: number } | null>(null);
  const [locState, setLocState] = useState<"idle" | "asking" | "denied">("idle");
  const [uploading, setUploading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!isLoggedIn()) {
      router.replace(`/login?next=${encodeURIComponent(here)}`);
      return;
    }
    (async () => {
      try {
        setMe(await api<MarketMe>("/market/me"));
        if (listingId) {
          const l = await api<Listing>(`/market/listings/${listingId}`);
          if (!l.is_mine) return router.replace(`/market/${listingId}`);
          setForm({
            title: l.title, description: l.description ?? "", category: l.category, condition: l.condition,
            price: String(l.price_paise / 100), locality: l.locality ?? "",
          });
          setPhotos(l.photo_urls.map((u) => ({ id: idFromUrl(u), src: mediaUrl(u) ?? "" })));
          setShowWa(l.show_whatsapp);
        }
        setReady(true);
      } catch {
        setFailed(true);
      }
    })();
  }, [router, listingId, here]);

  async function askLocation() {
    setLocState("asking");
    const p = await getPosition(15000);
    setCoords(p);
    setLocState(p ? "idle" : "denied");
  }

  async function addPhotos(files: FileList | null) {
    if (!files?.length) return;
    setError(null);
    setUploading(true);
    try {
      for (const f of Array.from(files).slice(0, MAX_PHOTOS - photos.length)) {
        const p = await uploadPhoto(f);
        setPhotos((prev) => (prev.length < MAX_PHOTOS ? [...prev, p] : prev));
      }
    } catch (e) {
      setError(t(e instanceof Error && !("status" in e) ? "mk_photoError" : errorKey(e)));
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (!photos.length) return setError(t("mk_photosCount"));
    if (!editing && !coords) return setError(t("mk_locationNeeded"));
    const price = Math.round(Number(form.price || "0") * 100);
    if (!Number.isFinite(price) || price < 0) return setError(t("e_checkInput"));
    const body = {
      title: form.title.trim(), description: form.description.trim() || null, category: form.category,
      condition: form.condition, price_paise: price, locality: form.locality.trim() || null,
      photo_ids: photos.map((p) => p.id), show_whatsapp: showWa, ...(editing ? {} : { lat: coords!.lat, lng: coords!.lng }),
    };
    setBusy(true);
    try {
      const l = await api<Listing>(editing ? `/market/listings/${listingId}` : "/market/listings", {
        method: editing ? "PATCH" : "POST", body: JSON.stringify(body),
      });
      router.replace(`/market/${l.id}`);
    } catch (err) {
      setError(t(errorKey(err)));
      setBusy(false);
    }
  }

  if (!ready) return <PageLoading failed={failed} />;
  if (me && !me.has_name) {
    return (
      <main className="card stack">
        <h1>{t("mk_sell")}</h1>
        <p>{t("mk_nameFirst")}</p>
        <Link className="btn" href={`/profile?next=${encodeURIComponent(here)}`}>{t("profile")}</Link>
      </main>
    );
  }
  if (!editing && me && me.active_count >= me.max_active) {
    return (
      <main className="card stack">
        <h1>{t("mk_sell")}</h1>
        <p>{t("mk_limit")}</p>
        <Link className="btn" href="/market/mine">{t("mk_mine")}</Link>
      </main>
    );
  }

  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
    setForm({ ...form, [k]: e.target.value });

  return (
    <main>
      <form className="card stack" onSubmit={submit}>
        <h1>{editing ? t("mk_editTitle") : t("mk_sell")}</h1>
        {!editing && me && <div className="note">{t("mk_limitInfo").replace("{n}", String(me.active_count))}</div>}

        <div>
          <div style={{ fontWeight: 600, marginBottom: 6 }}>{t("mk_photos")}</div>
          <div className="mk-photos">
            {photos.map((p, i) => (
              <div className="mk-photo" key={p.id}>
                <img src={p.src} alt={`${i + 1}`} />
                <button type="button" aria-label={t("mk_remove")} onClick={() => setPhotos(photos.filter((x) => x.id !== p.id))}>×</button>
              </div>
            ))}
            {photos.length < MAX_PHOTOS && (
              <>
                {/* A real button so keyboard and screen-reader users can add photos (a hidden input is not focusable). */}
                <button type="button" className="mk-add" disabled={uploading} onClick={() => fileRef.current?.click()}>
                  {uploading ? t("mk_uploading") : `+ ${t("mk_addPhoto")}`}
                </button>
                <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp" multiple hidden tabIndex={-1}
                  aria-hidden disabled={uploading} onChange={(e) => addPhotos(e.target.files)} />
              </>
            )}
          </div>
        </div>

        <div>
          <label htmlFor="mk-title">{t("mk_itemTitle")}</label>
          <input id="mk-title" type="text" value={form.title} onChange={set("title")} required minLength={3} maxLength={80} />
        </div>
        <div className="row">
          <div>
            <label htmlFor="mk-cat">{t("mk_category")}</label>
            <select id="mk-cat" value={form.category} onChange={set("category")} required>
              <option value="" disabled>—</option>
              {MARKET_CATEGORIES.map((c) => <option key={c} value={c}>{t(catKey(c))}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="mk-cond">{t("mk_condition")}</label>
            <select id="mk-cond" value={form.condition} onChange={set("condition")}>
              {CONDITIONS.map((c) => <option key={c} value={c}>{t(condKey(c))}</option>)}
            </select>
          </div>
        </div>
        <div>
          <label htmlFor="mk-price">{t("mk_price")}</label>
          <input id="mk-price" type="number" inputMode="decimal" min={0} max={100000000} step="1" value={form.price}
            onChange={set("price")} required />
        </div>
        <div>
          <label htmlFor="mk-desc">{t("mk_description")}</label>
          <textarea id="mk-desc" rows={4} maxLength={2000} value={form.description} onChange={set("description")} />
        </div>
        <div>
          <label htmlFor="mk-loc">{t("mk_locality")}</label>
          <input id="mk-loc" type="text" maxLength={80} value={form.locality} onChange={set("locality")} />
        </div>

        {!editing && (
          <div className="card stack" style={{ background: "var(--surface)" }}>
            {coords ? (
              <div className="success">{t("mk_locationOk")}</div>
            ) : (
              <>
                <div className="note">{t("mk_locationNeeded")}</div>
                {locState === "denied" && <div className="error">{t("mk_locationDenied")}</div>}
                <button type="button" className="btn secondary" onClick={askLocation} disabled={locState === "asking"}>
                  📍 {t("mk_allowLocation")}
                </button>
              </>
            )}
          </div>
        )}

        <label className="check">
          <input type="checkbox" checked={showWa} onChange={(e) => setShowWa(e.target.checked)} />
          <span>
            {t("mk_showWhatsapp")}
            <br />
            <span className="muted">{t("mk_showWhatsappHelp")}</span>
          </span>
        </label>

        <div className="note">🚫 {t("mk_prohibited")}</div>
        <button className="btn" disabled={busy || uploading || (!editing && !coords)}>
          {editing ? t("mk_saveChanges") : t("mk_post")}
        </button>
        {error && <div className="error" role="alert">{error}</div>}
      </form>
    </main>
  );
}

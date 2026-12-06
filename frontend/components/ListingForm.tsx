"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { PageLoading } from "@/components/LoadError";
import { api, isLoggedIn } from "@/lib/api";
import { errorKey } from "@/lib/errors";
import { useI18n } from "@/lib/i18n";
import {
  catKey, condKey, CONDITIONS, FUELS, gbLabel, getPosition, type Listing, MARKET_CATEGORIES, MATERIALS, type MarketMe,
  MAX_PHOTOS, mediaUrl, OWNERS, RAM_GB, STORAGE_GB, uploadPhoto, YEARS_BACK,
} from "@/lib/market";
import type { MessageKey } from "@/lib/messages";

type Photo = { id: string; src: string };
/** Optional fields as form text ("" = not filled). Yes/no fields: "" | "yes" | "no". */
const EMPTY_EXTRAS = {
  brand: "", model: "", purchase_year: "", has_bill: "", has_warranty: "", price_negotiable: "",
  storage_gb: "", ram_gb: "", km_driven: "", fuel: "", owner: "", material: "", size: "",
};
type Extras = typeof EMPTY_EXTRAS;
const yn = (v: boolean | null) => (v === null ? "" : v ? "yes" : "no");
const toBool = (v: string) => (v === "" ? null : v === "yes");
const toInt = (v: string) => (v.trim() === "" ? null : Number(v));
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
  const [form, setForm] = useState({ title: "", description: "", category: "", condition: "", price: "", locality: "" });
  const [extras, setExtras] = useState<Extras>(EMPTY_EXTRAS);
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
          const d = l.details;
          setExtras({
            brand: l.brand ?? "", model: l.model ?? "", purchase_year: l.purchase_year ? String(l.purchase_year) : "",
            has_bill: yn(l.has_bill), has_warranty: yn(l.has_warranty), price_negotiable: yn(l.price_negotiable),
            storage_gb: d.storage_gb ? String(d.storage_gb) : "", ram_gb: d.ram_gb ? String(d.ram_gb) : "",
            km_driven: d.km_driven !== undefined ? String(d.km_driven) : "", fuel: d.fuel ?? "",
            owner: d.owner ? String(d.owner) : "", material: d.material ?? "", size: d.size ?? "",
          });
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
    const km = toInt(extras.km_driven);
    if (km !== null && (!Number.isInteger(km) || km < 0 || km > 1_000_000)) return setError(t("e_checkInput"));
    // Only the extras of the chosen category are sent (the server refuses the others).
    const details = Object.fromEntries(Object.entries({
      storage_gb: form.category === "mobiles" ? toInt(extras.storage_gb) : null,
      ram_gb: form.category === "mobiles" ? toInt(extras.ram_gb) : null,
      km_driven: form.category === "vehicles" ? km : null,
      fuel: form.category === "vehicles" ? extras.fuel || null : null,
      owner: form.category === "vehicles" ? toInt(extras.owner) : null,
      material: form.category === "furniture" ? extras.material || null : null,
      size: form.category === "fashion" ? extras.size.trim() || null : null,
    }).filter(([, v]) => v !== null));
    const body = {
      title: form.title.trim(), description: form.description.trim() || null, category: form.category || null,
      condition: form.condition, price_paise: price, locality: form.locality.trim() || null,
      photo_ids: photos.map((p) => p.id), show_whatsapp: showWa, ...(editing ? {} : { lat: coords!.lat, lng: coords!.lng }),
      brand: extras.brand.trim() || null, model: extras.model.trim() || null, purchase_year: toInt(extras.purchase_year),
      has_bill: toBool(extras.has_bill), has_warranty: toBool(extras.has_warranty),
      price_negotiable: toBool(extras.price_negotiable), details,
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
  if (me?.is_shop_owner) {
    return (
      <main className="card stack">
        <h1>{t("mk_sell")}</h1>
        <p>{t("mk_shopOwner")}</p>
        <Link className="btn" href="/retailer">{t("mk_goToShop")}</Link>
        <Link className="btn secondary" href="/market">{t("mk_open")}</Link>
      </main>
    );
  }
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
  const setX = (k: keyof Extras) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setExtras({ ...extras, [k]: e.target.value });
  const thisYear = new Date().getFullYear();
  const years = Array.from({ length: YEARS_BACK + 1 }, (_, i) => thisYear - i);
  const pick = (id: keyof Extras, label: MessageKey, options: { v: string; label: string }[]) => (
    <div>
      <label htmlFor={`mk-${id}`}>{t(label)}</label>
      <select id={`mk-${id}`} value={extras[id]} onChange={setX(id)}>
        <option value="">—</option>
        {options.map((o) => <option key={o.v} value={o.v}>{o.label}</option>)}
      </select>
    </div>
  );
  const yesNo = [{ v: "yes", label: t("mk_yes") }, { v: "no", label: t("mk_no") }];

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
                <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp" hidden tabIndex={-1}
                  aria-hidden disabled={uploading} onChange={(e) => addPhotos(e.target.files)} />
              </>
            )}
          </div>
        </div>

        <div>
          <label htmlFor="mk-title">{t("mk_itemTitle")} *</label>
          <input id="mk-title" type="text" value={form.title} onChange={set("title")} required minLength={3} maxLength={80} />
        </div>
        <div className="row">
          <div>
            <label htmlFor="mk-cat">{t("mk_categoryOptional")}</label>
            <select id="mk-cat" value={form.category} onChange={set("category")}>
              <option value="">—</option>
              {MARKET_CATEGORIES.map((c) => <option key={c} value={c}>{t(catKey(c))}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="mk-cond">{t("mk_condition")} *</label>
            <select id="mk-cond" value={form.condition} onChange={set("condition")} required>
              <option value="" disabled>{t("mk_chooseCondition")}</option>
              {CONDITIONS.map((c) => <option key={c} value={c}>{t(condKey(c))}</option>)}
            </select>
          </div>
        </div>
        <div>
          <label htmlFor="mk-price">{t("mk_price")} *</label>
          <input id="mk-price" type="number" inputMode="decimal" min={0} max={100000000} step="1" value={form.price}
            onChange={set("price")} required />
        </div>
        {pick("price_negotiable", "mk_priceType", [{ v: "no", label: t("mk_fixed") }, { v: "yes", label: t("mk_negotiable") }])}

        <fieldset className="plain stack mk-more">
          <legend>{t("mk_moreDetails")}</legend>
          <div className="row">
            <div>
              <label htmlFor="mk-brand">{t("mk_brand")}</label>
              <input id="mk-brand" type="text" maxLength={40} value={extras.brand} onChange={setX("brand")} />
            </div>
            <div>
              <label htmlFor="mk-model">{t("mk_model")}</label>
              <input id="mk-model" type="text" maxLength={60} value={extras.model} onChange={setX("model")} />
            </div>
          </div>
          {pick("purchase_year", "mk_purchaseYear", years.map((y) => ({ v: String(y), label: String(y) })))}
          <div className="row">
            {pick("has_bill", "mk_hasBill", yesNo)}
            {pick("has_warranty", "mk_hasWarranty", yesNo)}
          </div>
          {form.category === "mobiles" && (
            <div className="row">
              {pick("storage_gb", "mk_storage", STORAGE_GB.map((g) => ({ v: String(g), label: gbLabel(g) })))}
              {pick("ram_gb", "mk_ram", RAM_GB.map((g) => ({ v: String(g), label: gbLabel(g) })))}
            </div>
          )}
          {form.category === "vehicles" && (
            <>
              <div>
                <label htmlFor="mk-km_driven">{t("mk_km")}</label>
                <input id="mk-km_driven" type="number" inputMode="numeric" min={0} max={1000000} step="1"
                  value={extras.km_driven} onChange={setX("km_driven")} />
              </div>
              <div className="row">
                {pick("fuel", "mk_fuel", FUELS.map((f) => ({ v: f, label: t(`mk_fuel_${f}` as MessageKey) })))}
                {pick("owner", "mk_owner", OWNERS.map((o) => ({ v: String(o), label: t(`mk_owner_${o}` as MessageKey) })))}
              </div>
            </>
          )}
          {form.category === "furniture" && pick("material", "mk_material",
            MATERIALS.map((m) => ({ v: m, label: t(`mk_material_${m}` as MessageKey) })))}
          {form.category === "fashion" && (
            <div>
              <label htmlFor="mk-size">{t("mk_size")}</label>
              <input id="mk-size" type="text" maxLength={20} value={extras.size} onChange={setX("size")} />
            </div>
          )}
        </fieldset>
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

        <div className="note">* {t("mk_requiredNote")}</div>
        <div className="note">🚫 {t("mk_prohibited")}</div>
        <button className="btn" disabled={busy || uploading || (!editing && !coords)}>
          {editing ? t("mk_saveChanges") : t("mk_post")}
        </button>
        {error && <div className="error" role="alert">{error}</div>}
      </form>
    </main>
  );
}

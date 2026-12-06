"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import ListingCard from "@/components/ListingCard";
import { api, isLoggedIn } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import {
  catKey, DEFAULT_MARKET_RADIUS, getPosition, type ListingCard as Card, MARKET_CATEGORIES, MARKET_RADII, type MarketMe,
  type MarketSearch,
} from "@/lib/market";

type Coords = { lat: number; lng: number } | null;
type Sort = "new" | "near" | "price_low" | "price_high";
const RADIUS_KEY = "showcase.marketRadius";

function savedRadius(): number {
  try {
    const r = Number(localStorage.getItem(RADIUS_KEY));
    return (MARKET_RADII as readonly number[]).includes(r) ? r : DEFAULT_MARKET_RADIUS;
  } catch {
    return DEFAULT_MARKET_RADIUS;
  }
}

export default function MarketPage() {
  const { t } = useI18n();
  const router = useRouter();
  const [coords, setCoords] = useState<Coords | undefined>(undefined);
  const [radius, setRadius] = useState<number>(DEFAULT_MARKET_RADIUS);
  const [category, setCategory] = useState("");
  const [term, setTerm] = useState("");
  const [sort, setSort] = useState<Sort>("new");
  const [society, setSociety] = useState(false);
  const [me, setMe] = useState<MarketMe | null>(null);
  const [res, setRes] = useState<MarketSearch | null>(null);
  const [failed, setFailed] = useState(false);
  const [more, setMore] = useState(false);

  useEffect(() => {
    if (!isLoggedIn()) {
      router.replace(`/login?next=${encodeURIComponent("/market")}`);
      return;
    }
    setRadius(savedRadius());
    api<MarketMe>("/market/me").then(setMe).catch(() => {});
    const fallback = setTimeout(() => setCoords((c) => (c === undefined ? null : c)), 4000);
    getPosition(8000).then((p) => { clearTimeout(fallback); setCoords((c) => p ?? (c === undefined ? null : c)); });
    return () => clearTimeout(fallback);
  }, [router]);

  const load = useCallback(async (offset: number) => {
    const qs = new URLSearchParams({ radius_km: String(radius), sort, offset: String(offset) });
    if (coords) { qs.set("lat", String(coords.lat)); qs.set("lng", String(coords.lng)); }
    if (category) qs.set("category", category);
    if (term.trim()) qs.set("q", term.trim());
    if (society) qs.set("society_only", "true");
    try {
      const r = await api<MarketSearch>(`/market/listings?${qs}`);
      setFailed(false);
      setRes((prev) => (offset === 0 || !prev ? r : { ...r, items: [...prev.items, ...r.items] }));
    } catch {
      setFailed(true);
    } finally {
      setMore(false);
    }
  }, [coords, radius, category, term, sort, society]);

  useEffect(() => {
    if (coords === undefined) return;
    const id = setTimeout(() => load(0), term ? 350 : 0);
    return () => clearTimeout(id);
  }, [coords, load, term]);

  function pickRadius(r: number) {
    setRadius(r);
    try { localStorage.setItem(RADIUS_KEY, String(r)); } catch { /* ignore */ }
  }

  const items: Card[] = res?.items ?? [];
  return (
    <main className="stack">
      <h1>{t("mk_title")}</h1>
      {me?.is_shop_owner ? (
        <div className="note">{t("mk_shopOwner")}</div>
      ) : (
        <div className="row">
          <Link className="btn" href="/market/new">+ {t("mk_sell")}</Link>
          <Link className="btn secondary" href="/market/mine">
            {t("mk_mine")}{me ? ` (${me.active_count}/${me.max_active})` : ""}
          </Link>
        </div>
      )}
      <div className="card stack">
        <input type="search" aria-label={t("mk_searchPh")} placeholder={t("mk_searchPh")} value={term} maxLength={60}
          onChange={(e) => setTerm(e.target.value)} />
        <div>
          <div className="muted" style={{ marginBottom: 6 }}>{t("mk_within")}</div>
          <div className="chips">
            {MARKET_RADII.map((r) => (
              <button key={r} className={`chip ${r === radius ? "on" : ""}`} aria-pressed={r === radius} onClick={() => pickRadius(r)}>
                {r} {t("km")}
              </button>
            ))}
          </div>
        </div>
        <div className="mk-filters">
          <select aria-label={t("mk_category")} value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">{t("mk_allCategories")}</option>
            {MARKET_CATEGORIES.map((c) => <option key={c} value={c}>{t(catKey(c))}</option>)}
          </select>
          <select aria-label={t("mk_sortBy")} value={sort} onChange={(e) => setSort(e.target.value as Sort)}>
            <option value="new">{t("mk_sort_new")}</option>
            {coords && <option value="near">{t("mk_sort_near")}</option>}
            <option value="price_low">{t("mk_sort_price_low")}</option>
            <option value="price_high">{t("mk_sort_price_high")}</option>
          </select>
        </div>
        {me?.has_society && (
          <label className="check">
            <input type="checkbox" checked={society} onChange={(e) => setSociety(e.target.checked)} />
            <span>{t("mk_societyOnly")}</span>
          </label>
        )}
        {res && res.mode === "city" && (
          <div className="note">
            {t("mk_cityMode").replace("{city}", res.city ?? "")}{" "}
            <button className="linkbtn" style={{ color: "var(--navy)", padding: 0 }}
              onClick={() => getPosition().then((p) => p && setCoords(p))}>{t("useMyLocation")}</button>
          </div>
        )}
        {res?.mode === "radius" && <div className="note">📍 {t("usingLocation")}</div>}
      </div>

      {failed && (
        <div className="card error stack">{t("loadError")}
          <button className="btn secondary" onClick={() => load(0)}>{t("retry")}</button></div>
      )}
      {res === null && !failed ? (
        <div className="card">{t("loading")}</div>
      ) : res?.mode === "none" ? (
        <div className="card muted stack">{t("mk_noLocation")}
          <button className="btn secondary" onClick={() => getPosition().then((p) => p && setCoords(p))}>{t("useMyLocation")}</button>
        </div>
      ) : items.length === 0 && !failed ? (
        <div className="card muted">{t("mk_empty")}</div>
      ) : (
        <div className="mk-grid">{items.map((l) => <ListingCard key={l.id} l={l} />)}</div>
      )}
      {res?.has_more && (
        <button className="btn secondary" disabled={more} onClick={() => { setMore(true); load(items.length); }}>{t("loadMore")}</button>
      )}
      <div className="card note mk-safety">🛡️ {t("mk_safety")}</div>
    </main>
  );
}

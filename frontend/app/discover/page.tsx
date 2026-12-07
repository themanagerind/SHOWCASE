"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import {
  api, ApiError, distanceLabel, type Discovery, type DiscoveredShop, type Favourite, type FoundProduct, isLoggedIn, type Profile,
  photoSrc, type ProductSearch, RADIUS_OPTIONS, rupees,
} from "@/lib/api";
import MarketEntryCard from "@/components/MarketEntryCard";
import { useI18n } from "@/lib/i18n";

type Coords = { lat: number; lng: number } | null;
const PAGE = 20;

function getPosition(): Promise<Coords> {
  return new Promise((resolve) => {
    if (!("geolocation" in navigator)) return resolve(null);
    navigator.geolocation.getCurrentPosition(
      (p) => resolve({ lat: p.coords.latitude, lng: p.coords.longitude }),
      () => resolve(null),
      { enableHighAccuracy: false, timeout: 8000, maximumAge: 300000 },
    );
  });
}

export default function DiscoverPage() {
  const { t } = useI18n();
  const router = useRouter();
  const [coords, setCoords] = useState<Coords | undefined>(undefined); // undefined = still asking
  const [radius, setRadius] = useState<number>(5);
  const [shopQuery, setShopQuery] = useState(""); // shop name or category
  const [favourites, setFavourites] = useState<Favourite[]>([]);
  const [items, setItems] = useState<DiscoveredShop[] | null>(null);
  const [usedLocation, setUsedLocation] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<"shops" | "products">("shops");
  const [term, setTerm] = useState("");
  const [products, setProducts] = useState<FoundProduct[] | null>(null);
  const [productsFailed, setProductsFailed] = useState(false);
  const [retryKey, setRetryKey] = useState(0);
  const [favBusy, setFavBusy] = useState<string | null>(null);
  const [locBusy, setLocBusy] = useState(false);

  useEffect(() => {
    if (isLoggedIn()) {
      api<Profile>("/customers/me").then((p) => setRadius(p.search_radius_km)).catch(() => {});
      // My favourite shops come first; only shops that are open on Showcase right now (SPEC 4.8).
      api<Favourite[]>("/customers/me/favourites").then((f) => setFavourites(f.filter((x) => x.available))).catch(() => {});
    }
    // Owner decisions 2026-12-07: without location there are no suggestions (no nearby / pincode list), but a shop
    // can still be searched by name or category. An unanswered prompt keeps "waiting".
    getPosition().then(setCoords);
  }, []);

  const load = useCallback(async (offset: number) => {
    const qs = new URLSearchParams({ radius_km: String(radius), limit: String(PAGE), offset: String(offset) });
    if (coords) { qs.set("lat", String(coords.lat)); qs.set("lng", String(coords.lng)); }
    if (shopQuery.trim()) qs.set("q", shopQuery.trim());
    try {
      const r = await api<Discovery>(`/discovery/shops?${qs}`);
      setError(null);
      setUsedLocation(r.used_location);
      setItems((prev) => (offset === 0 ? r.items : [...(prev ?? []), ...r.items]));
      setHasMore(r.items.length === PAGE);
    } catch (e) {
      setItems([]);
      setError(e instanceof ApiError && e.code === "location_required" ? t("needLocation") : t("loadError"));
    }
  }, [coords, radius, shopQuery, t]);

  const searchOnly = coords === null; // location blocked / unavailable
  const searching = shopQuery.trim().length >= 2;
  useEffect(() => {
    if (coords === undefined || (coords === null && !searching)) return;
    const id = setTimeout(() => load(0), shopQuery ? 300 : 0);
    return () => clearTimeout(id);
  }, [coords, radius, shopQuery, searching, load]);

  useEffect(() => {
    if (tab !== "products" || !coords) return;
    if (term.trim().length < 2) {
      setProducts(null);
      return;
    }
    const id = setTimeout(async () => {
      const qs = new URLSearchParams({ q: term.trim(), radius_km: String(radius) });
      if (coords) { qs.set("lat", String(coords.lat)); qs.set("lng", String(coords.lng)); }
      try {
        setProducts((await api<ProductSearch>(`/discovery/products?${qs}`)).items);
        setProductsFailed(false);
      } catch {
        setProducts(null);
        setProductsFailed(true);
      }
    }, 300);
    return () => clearTimeout(id);
  }, [tab, term, coords, radius, retryKey]);

  async function toggleFavourite(shop: DiscoveredShop) {
    if (!isLoggedIn()) return router.push(`/login?next=${encodeURIComponent("/discover")}`);
    if (favBusy) return;
    setFavBusy(shop.slug);
    try {
      await api(`/customers/me/favourites/${shop.slug}`, { method: shop.is_favourite ? "DELETE" : "POST" });
      setItems((prev) => prev?.map((s) => (s.slug === shop.slug ? { ...s, is_favourite: !s.is_favourite } : s)) ?? null);
      api<Favourite[]>("/customers/me/favourites").then((f) => setFavourites(f.filter((x) => x.available))).catch(() => {});
    } catch {
      setError(t("genericError"));
    } finally {
      setFavBusy(null);
    }
  }

  if (coords === undefined) {
    return (
      <main className="stack">
        <h1>{t("discover")}</h1>
        <div className="card stack" role="status">📍 {t("loc_wait")}</div>
        <MarketEntryCard />
      </main>
    );
  }

  return (
    <main className="stack">
      <h1>{t("discover")}</h1>
      {searchOnly && (
        <div className="card stack" role="status">
          <h2>📍 {t("loc_needTitle")}</h2>
          <p>{t("loc_searchOnly")}</p>
          <p className="note">{t("loc_needHelp")}</p>
          <button className="btn secondary" disabled={locBusy} onClick={async () => {
            setLocBusy(true);
            setCoords(await getPosition());
            setLocBusy(false);
          }}>{t("retry")}</button>
        </div>
      )}
      {!searchOnly && <div className="tabs" role="tablist">
        <button role="tab" aria-selected={tab === "shops"} className={tab === "shops" ? "on" : ""} onClick={() => setTab("shops")}>
          {t("tabShops")}
        </button>
        <button role="tab" aria-selected={tab === "products"} className={tab === "products" ? "on" : ""} onClick={() => setTab("products")}>
          {t("tabProducts")}
        </button>
      </div>}
      <div className="card stack">
        {!searchOnly && <div>
          <div className="muted" style={{ marginBottom: 6 }}>{t("radius")}</div>
          <div className="chips">
            {RADIUS_OPTIONS.map((r) => (
              <button key={r} className={`chip ${r === radius ? "on" : ""}`} onClick={() => setRadius(r)}>
                {r} {t("km")}
              </button>
            ))}
          </div>
        </div>}
        {tab === "shops" || searchOnly ? (
          <input type="search" aria-label={t("searchShops")} placeholder={t("searchShops")} value={shopQuery} onChange={(e) => setShopQuery(e.target.value)} />
        ) : (
          <>
            <input type="search" aria-label={t("searchProducts")} placeholder={t("searchProducts")} value={term} onChange={(e) => setTerm(e.target.value)} autoFocus />
            <div className="note">{t("productSearchHint")}</div>
          </>
        )}
        {/* Always takes its line, so the list below does not jump when the location answer arrives (QA: CLS). */}
        {!searchOnly && <div className="note" style={{ minHeight: "1.6em" }}>
          {usedLocation && `📍 ${t("usingLocation")}`}
        </div>}
      </div>

      {tab === "products" && !searchOnly ? (
        productsFailed ? (
          <div className="card error stack">{t("loadError")}
            <button className="btn secondary" onClick={() => setRetryKey((k) => k + 1)}>{t("retry")}</button></div>
        ) : products === null ? null : products.length === 0 ? (
          <div className="card muted">{t("noProductsFound")}</div>
        ) : (
          products.map((p) => (
            <Link className="card fav plink" key={p.id} href={`/${p.shop_slug}`}>
              {p.photo ? <img className="thumb" src={photoSrc(p.photo) ?? undefined} alt="" loading="lazy" /> : <div className="thumb" />}
              <div className="info">
                <div className="pname">{p.name}</div>
                <div>
                  <span className="price">{rupees(p.price_paise)}</span>
                  {p.mrp_paise && p.mrp_paise > p.price_paise && <span className="mrp">{rupees(p.mrp_paise)}</span>}
                </div>
                <span className="badge">{t("walletDiscount")}: {rupees(p.wallet_discount_paise)}</span>
                {!p.in_stock && <span className="badge out">{t("outOfStock")}</span>}
                <div className="muted">
                  {p.shop_name} · <span className="cap">{p.shop_city}</span>
                  {p.distance_m !== null && <> · <span className="dist">{distanceLabel(p.distance_m, { m: t("u_m"), km: t("km") })}</span></>}
                </div>
              </div>
            </Link>
          ))
        )
      ) : (
        <>
          {/* Favourites show with or without location (owner decision 2026-12-07) */}
          {!shopQuery.trim() && favourites.length > 0 && (
            <>
              <h2 className="section-title">♥ {t("favourites")}</h2>
              {favourites.map((f) => (
                <div className="card fav" key={`fav-${f.slug}`}>
                  {f.photo ? <img className="thumb" src={photoSrc(f.photo) ?? undefined} alt="" loading="lazy" /> : <div className="thumb" />}
                  <div className="info">
                    <Link href={`/${f.slug}`}>{f.shop_name}</Link>
                    <div className="muted">{f.category} · <span className="cap">{f.city}</span></div>
                  </div>
                </div>
              ))}
              {!searchOnly && <h2 className="section-title">📍 {t("nearbyShops").replace("{n}", String(radius))}</h2>}
            </>
          )}
          {error && (
            <div className="card error stack">{error}
              <button className="btn secondary" onClick={() => load(0)}>{t("retry")}</button></div>
          )}
          {searchOnly && !searching ? null : items === null ? (
            <div className="card" style={{ minHeight: 240 }}>{t("loading")}</div>
          ) : items.length === 0 && !error ? (
            <div className="card muted">{t("noShopsNearby")}</div>
          ) : (
            items.filter((s) => shopQuery.trim() || !favourites.some((f) => f.slug === s.slug)).map((s) => (
              <div className="card fav" key={s.slug}>
                {s.photo ? <img className="thumb" src={photoSrc(s.photo) ?? undefined} alt="" loading="lazy" /> : <div className="thumb" />}
                <div className="info">
                  <Link href={`/${s.slug}`}>{s.shop_name}</Link>
                  <div className="muted">
                    {s.category} · <span className="cap">{s.city}</span>
                    {s.rating_count > 0 && ` · ★ ${s.rating_avg.toFixed(1)}`}
                  </div>
                  {s.distance_m !== null && <div className="dist">{distanceLabel(s.distance_m, { m: t("u_m"), km: t("km") })} {t("away")}</div>}
                </div>
                <button className={`heart ${s.is_favourite ? "on" : ""}`} onClick={() => toggleFavourite(s)} disabled={favBusy === s.slug}
                  aria-label={s.is_favourite ? t("inFavourites") : t("addFavourite")}>
                  {s.is_favourite ? "♥" : "♡"}
                </button>
              </div>
            ))
          )}
        </>
      )}
      {(tab === "shops" || searchOnly) && (!searchOnly || searching) && hasMore && <button className="btn secondary" onClick={() => load(items?.length ?? 0)}>{t("loadMore")}</button>}
      <MarketEntryCard />
    </main>
  );
}

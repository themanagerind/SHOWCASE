// Community Marketplace client helpers (SPEC 4.13).
import { api, API_URL, rupees } from "@/lib/api";
import type { MessageKey } from "@/lib/messages";

const API_ORIGIN = new URL(API_URL).origin;

export const MARKET_CATEGORIES = [
  "mobiles", "electronics", "furniture", "home_kitchen", "books", "kids", "sports", "fashion", "bicycles",
  "vehicles", "other",
] as const;
export type MarketCategory = (typeof MARKET_CATEGORIES)[number];
export const CONDITIONS = ["LIKE_NEW", "GOOD", "FAIR"] as const;
export const MARKET_RADII = [2, 5, 10, 20, 30] as const; // 30 km is the maximum (owner decision)
export const DEFAULT_MARKET_RADIUS = 10;
export const MAX_PHOTOS = 1; // owner decision 2026-12-06: one photo per item
export const MAX_ACTIVE = 5;

export type ListingCard = {
  id: string;
  title: string;
  category: MarketCategory;
  price_paise: number;
  condition: (typeof CONDITIONS)[number];
  locality: string | null;
  city: string;
  photo_url: string | null;
  distance_km: number | null;
  status: "ACTIVE" | "SOLD" | "EXPIRED";
  created_at: string;
  expires_at: string;
};

export type Seller = { id: string; name: string; photo_url: string | null; city: string | null; member_since: string };

export type Listing = ListingCard & {
  description: string | null;
  photo_urls: string[];
  is_mine: boolean;
  seller: Seller;
  show_whatsapp: boolean; // seller's choice; the number comes only from POST /listings/{id}/whatsapp on a tap
  brand: string | null;
  model: string | null;
  purchase_year: number | null;
  has_bill: boolean | null;
  has_warranty: boolean | null;
  price_negotiable: boolean | null; // null = not said
  details: ListingDetails;
};

/** Category extras (all optional); the server checks the same lists (market_service.DETAIL_FIELDS). */
export type ListingDetails = {
  storage_gb?: number; ram_gb?: number; // mobiles
  km_driven?: number; fuel?: string; owner?: number; // vehicles
  material?: string; // furniture
  size?: string; // fashion
};
export const STORAGE_GB = [8, 16, 32, 64, 128, 256, 512, 1024] as const;
export const RAM_GB = [1, 2, 3, 4, 6, 8, 12, 16] as const;
export const FUELS = ["PETROL", "DIESEL", "CNG", "ELECTRIC"] as const;
export const OWNERS = [1, 2, 3] as const; // 3 = third owner or more
export const MATERIALS = ["WOOD", "METAL", "PLASTIC", "OTHER"] as const;
export const YEARS_BACK = 30;
export const gbLabel = (gb: number) => (gb >= 1024 ? `${gb / 1024} TB` : `${gb} GB`);

/** wa.me link with a ready message in the buyer's language. */
export function whatsappLink(number: string, l: Listing, t: (k: MessageKey) => string) {
  const text = t("mk_waText").replace("{title}", l.title).replace("{price}", priceLabel(l.price_paise, t));
  return `https://wa.me/${number}?text=${encodeURIComponent(text)}`;
}

export type MarketSearch = { mode: "radius" | "city" | "none"; city: string | null; items: ListingCard[]; has_more: boolean };

export type MarketMe = {
  customer_id: string;
  has_name: boolean;
  is_shop_owner: boolean; // shop owners sell in their shop, not here
  active_count: number;
  max_active: number;
  photo_url: string | null;
  has_society: boolean;
  city: string | null;
};

export type MarketProfile = {
  id: string;
  name: string;
  photo_url: string | null;
  city: string | null;
  member_since: string;
  sold_count: number;
  listings: ListingCard[];
};

export const mediaUrl = (u: string | null) => (u ? `${API_ORIGIN}${u}` : null);

export const catKey = (c: string) => `mk_cat_${c}` as MessageKey;
export const condKey = (c: string) => `mk_cond_${c}` as MessageKey;

export function priceLabel(paise: number, t: (k: MessageKey) => string) {
  return paise === 0 ? t("mk_free") : rupees(paise);
}

/** "< 1 km" or "~3 km": the server only sends whole km so the seller's exact place stays private. */
export function kmLabel(km: number | null, t: (k: MessageKey) => string) {
  if (km === null) return null;
  return km === 0 ? t("mk_underKm") : t("mk_aboutKm").replace("{n}", String(km));
}

/** Shrink a phone photo to at most 1600 px and ~900 KB JPEG before upload (the server limit is 1 MB). */
export async function compressImage(file: File): Promise<Blob> {
  const bitmap = await createImageBitmap(file, { imageOrientation: "from-image" } as ImageBitmapOptions);
  const scale = Math.min(1, 1600 / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("canvas");
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close?.();
  for (const q of [0.82, 0.7, 0.55, 0.4]) {
    const blob = await new Promise<Blob | null>((r) => canvas.toBlob(r, "image/jpeg", q));
    if (blob && blob.size <= 900_000) return blob;
  }
  throw new Error("too_big");
}

export async function uploadPhoto(file: File, purpose: "LISTING" | "AVATAR" = "LISTING") {
  const blob = await compressImage(file);
  const r = await api<{ id: string; url: string }>(`/market/photos?purpose=${purpose}`, {
    method: "POST", body: blob, headers: { "Content-Type": "image/jpeg" },
  });
  // The server shows a photo only once it is attached, so preview the local copy until then.
  return { id: r.id, src: URL.createObjectURL(blob) };
}

export function getPosition(timeout = 10000): Promise<{ lat: number; lng: number } | null> {
  return new Promise((resolve) => {
    if (typeof navigator === "undefined" || !("geolocation" in navigator)) return resolve(null);
    navigator.geolocation.getCurrentPosition(
      (p) => resolve({ lat: p.coords.latitude, lng: p.coords.longitude }),
      () => resolve(null),
      { enableHighAccuracy: false, timeout, maximumAge: 300000 },
    );
  });
}

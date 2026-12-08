"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, ApiError, isLoggedIn, loginPath } from "./api";
import { errorKey as commonErrorKey } from "./errors";
import { intlLocale, type Lang, type MessageKey } from "./messages";

export type MyShop = {
  id: string;
  slug: string;
  shop_name: string;
  category: string;
  partner_type_id?: string | null; // null = not chosen yet (SPEC 3)
  partner_type_code?: string | null;
  partner_type_name?: string | null;
  city: string;
  whatsapp_url: string | null;
  plan_code: string | null;
  subscription_status: string | null;
  plan_expired: boolean;
  products_locked_until: string | null;
  can_change_products_now: boolean;
  swap_locks: boolean;
  first_listing_free: boolean;
  active_products: number;
  max_products: number | null;
  max_photos: number; // photos per product and for the shop on this plan (SPEC 4.2a)
  photos: string[];
  customers_count: number;
  share_link: string;
  rating_avg: number;
  rating_count: number;
  approval_status: "PENDING" | "APPROVED" | "REJECTED";
  rejection_reason: string | null;
  deletion_requested_at?: string | null; // DPDP (audit P6-01)
};

export type OwnProduct = {
  id: string;
  name: string;
  description: string | null;
  category: string | null;
  price_paise: number;
  mrp_paise: number | null;
  wallet_discount_paise: number;
  stock_qty: number;
  photos: string[];
  is_active: boolean;
};

export type ProductInput = {
  name: string;
  description?: string | null;
  price_paise: number;
  mrp_paise?: number | null;
  wallet_discount_paise: number;
  stock_qty: number;
  photos?: string[];
};

/** Loads the signed-in retailer's shop; sends to login / shop setup when needed. */
export function useMyShop() {
  const router = useRouter();
  const [shop, setShop] = useState<MyShop | null>(null);
  const [failed, setFailed] = useState(false);

  const reload = useCallback(async () => {
    try {
      setShop(await api<MyShop>("/retailers/me"));
      setFailed(false);
    } catch (e) {
      if (e instanceof ApiError && e.code === "no_shop") router.replace("/retailer/setup");
      // Not signed in, or signed in with the customer account: shop pages need the shop-owner login.
      else if (e instanceof ApiError && (e.status === 401 || e.code === "retailer_account_only")) router.replace(loginPath(location.pathname));
      else setFailed(true);
    }
  }, [router]);

  useEffect(() => {
    if (!isLoggedIn()) {
      router.replace(loginPath(location.pathname)); // back to this page (deep audit B6)
      return;
    }
    reload();
  }, [reload, router]);

  return { shop, reload, failed };
}

/** "2,899.50" / "2899.5" → 289950 paise. Returns NaN for invalid input. */
export function toPaise(rupees: string): number {
  const clean = rupees.replace(/,/g, "").trim();
  if (!/^\d+(\.\d{1,2})?$/.test(clean)) return NaN;
  const [whole, frac = ""] = clean.split(".");
  return Number(whole) * 100 + Number(frac.padEnd(2, "0"));
}

export const toRupeesInput = (paise: number | null | undefined) =>
  paise == null ? "" : (paise / 100).toString();

/** Does the next add / hide / swap start the 7-day lock? */
export const changeWillLock = (shop: MyShop, kind: "add" | "remove" | "swap") =>
  shop.swap_locks && !(kind === "add" && shop.first_listing_free);

export function errorKey(e: unknown): MessageKey {
  if (!(e instanceof ApiError)) return "genericError";
  return (
    ({
      product_limit: "r_errLimit",
      weekly_lock: "r_errLock",
      subscription_required: "r_errPlan",
      invalid_discount: "r_errDiscount",
      photo_limit: "ph_errLimit",
      photo_invalid: "mk_photoError",
      photo_not_yours: "ph_errNotYours",
      photo_duplicate: "ph_errDuplicate",
    } as Record<string, MessageKey>)[e.code] ?? commonErrorKey(e)
  );
}

export const fmtDate = (iso: string, lang: Lang) =>
  new Date(iso).toLocaleString(intlLocale(lang), {
    timeZone: "Asia/Kolkata", day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit",
  });

/** Uploads an already-shrunk JPEG; returns the photo's path to save in `photos`. */
export async function uploadShopPhoto(blob: Blob): Promise<string> {
  const r = await api<{ id: string; url: string }>("/retailers/me/photos", {
    method: "POST", body: blob, headers: { "Content-Type": "image/jpeg" },
  });
  return r.url;
}

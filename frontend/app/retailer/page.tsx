"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, logout, rupees } from "@/lib/api";
import ShopPhotos from "@/components/ShopPhotos";
import ShopDeletionRequest from "@/components/ShopDeletionRequest";
import DeviceSessions from "@/components/DeviceSessions";
import RetailerNav from "@/components/RetailerNav";
import RewardCard from "@/components/RewardCard";
import PartnerTypeAsk from "@/components/PartnerTypeAsk";
import { PageLoading } from "@/components/LoadError";
import { useI18n } from "@/lib/i18n";
import { fmtDate, useMyShop } from "@/lib/retailer";

export default function RetailerDashboard() {
  const { t, lang } = useI18n();
  const { shop, failed, reload } = useMyShop();
  const [walletPaise, setWalletPaise] = useState<number | null>(null);
  useEffect(() => { if (shop) api<{ balance_paise: number }>("/retailers/me/wallet").then((w) => setWalletPaise(w.balance_paise)); }, [shop]);
  if (!shop) return <PageLoading failed={failed} />;

  const live = !!shop.plan_code;
  const approved = shop.approval_status === "APPROVED";
  return (
    <main className="stack">
      <RetailerNav />
      {!shop.partner_type_id && <PartnerTypeAsk onSaved={reload} />}
      <div className="card stack">
        <div>
          <h1>{shop.shop_name}</h1>
          <div className="muted">{shop.category} · <span className="cap">{shop.city}</span></div>
        </div>
        {approved && <div>
          <span className="muted">{t("r_plan")}: </span>
          {live ? (
            <>
              <span className="plan-pill">{shop.plan_code}</span>
              <span className="status-pill">{["TRIAL", "ACTIVE", "GRACE", "EXPIRED"].includes(shop.subscription_status ?? "")
                ? t(`p_${shop.subscription_status}` as "p_ACTIVE") : shop.subscription_status}</span>
            </>
          ) : (
            <span className="plan-pill" style={{ background: "var(--danger)" }}>{shop.plan_expired ? t("p_EXPIRED") : "—"}</span>
          )}
        </div>}
        {shop.approval_status === "PENDING" && (
          <div className="banner info"><b>⏳ {t("ap_pendingTitle")}</b><br />{t("ap_pending")}</div>
        )}
        {shop.approval_status === "REJECTED" && (
          <div className="banner warn">
            <b>{t("ap_rejectedTitle")}</b><br />{t("ap_reason")} {shop.rejection_reason}<br />{t("ap_rejectedHelp")}
          </div>
        )}
        {approved && !live && <div className="banner warn">{shop.plan_expired ? t("r_expiredDash") : t("r_noPlan")}</div>}
        {shop.subscription_status === "TRIAL" && <div className="banner ok">{t("p_TRIAL")}</div>}
        {shop.subscription_status === "GRACE" && <div className="banner warn">{t("p_GRACE")} — {t("p_renew")}</div>}
        {approved ? (
          <Link className="btn secondary" href="/retailer/plan">{t("p_seePlans")}</Link>
        ) : (
          <Link className="btn secondary" href="/retailer/setup">
            {shop.approval_status === "REJECTED" ? t("ap_fixAndResubmit") : t("ap_editTitle")}
          </Link>
        )}
      </div>
      <ShopPhotos initial={shop.photos} max={shop.max_photos} />

      <div className="stats">
        <div className="stat">
          <div className="num">
            {shop.active_products}
            <span style={{ fontSize: 16, color: "var(--muted)" }}> / {live || !approved ? shop.max_products ?? t("r_unlimited") : "—"}</span>
          </div>
          <div className="lbl">{t("r_activeProducts")}</div>
        </div>
        <div className="stat">
          <div className="num">{shop.customers_count}</div>
          <div className="lbl">{t("r_totalCustomers")}</div>
        </div>
        <div className="stat" style={{ gridColumn: "1 / -1" }}>
          <div className="num" style={{ color: "var(--green)" }}>{walletPaise === null ? "…" : rupees(walletPaise)}</div>
          <div className="lbl">{t("r_walletPoints")}</div>
        </div>
      </div>

      <RewardCard />

      {live && (
        shop.products_locked_until ? (
          <div className="banner warn">
            🔒 {t("r_lockedUntil")} <b>{fmtDate(shop.products_locked_until, lang)}</b>
            <br />{t("r_lockedHelp")}
          </div>
        ) : !shop.swap_locks ? (
          <div className="banner ok">{t("r_noLock")}</div>
        ) : shop.first_listing_free ? (
          <div className="banner ok">{t("r_firstListing")}</div>
        ) : (
          <div className="banner info">{t("r_lockWarn")}</div>
        )
      )}

      {!approved ? (
        <Link className="btn" href="/retailer/products">{t("r_products")}</Link>
      ) : live ? (
        <>
          <Link className="btn" href="/retailer/products">{t("r_products")}</Link>
          <div className="row">
            <Link className="btn secondary" href="/retailer/share">{t("r_share")}</Link>
            <Link className="btn secondary" href={`/${shop.slug}`}>{t("r_viewShop")}</Link>
          </div>
        </>
      ) : (
        <>
          <Link className="btn" href="/retailer/plan">{t("p_renew")}</Link>
          <Link className="btn secondary" href="/retailer/bookings">{t("rb_title")}</Link>
        </>
      )}

      {/* The shop account has no profile page: its devices and logout live here. */}
      <DeviceSessions />
      <ShopDeletionRequest requestedAt={shop.deletion_requested_at ?? null} onChange={reload} />
      <button type="button" className="btn secondary" onClick={async () => { await logout(); location.href = "/"; }}>
        {t("logout")}
      </button>
    </main>
  );
}

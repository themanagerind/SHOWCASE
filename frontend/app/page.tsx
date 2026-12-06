"use client";

import Link from "next/link";
import { useBrandLogo } from "@/lib/brand";
import { useI18n } from "@/lib/i18n";

export default function Home() {
  const { t } = useI18n();
  const logo = useBrandLogo();
  return (
    <main className="stack">
      <div className="card home-hero">
        {/* The logo already shows the name; the heading stays for screen readers and search engines. */}
        {logo && <img className="home-logo" src={logo} alt="" width={600} height={470} />}
        <h1 className={logo ? "sr-only" : undefined}>{t("appName")}</h1>
        <p className="muted">{t("tagline")}</p>
      </div>
      <Link className="btn" href="/discover">{t("discover")}</Link>
      <Link className="btn secondary" href="/favourites">{t("favourites")}</Link>
      <Link className="btn secondary" href="/retailer">🏪 {t("r_ownShopCta")}</Link>
    </main>
  );
}

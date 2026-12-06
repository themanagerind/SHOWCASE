"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, isLoggedIn } from "@/lib/api";
import { useBrandLogo } from "@/lib/brand";
import { useI18n } from "@/lib/i18n";

/** Home (owner request 2026-12-06): the logo in the centre with Login and Sign up below it. A logged-in person
 * goes straight to their own dashboard: shop, admin or user. */
export default function Home() {
  const { t } = useI18n();
  const logo = useBrandLogo();
  const router = useRouter();
  const [guest, setGuest] = useState<boolean | null>(null);
  useEffect(() => {
    if (!isLoggedIn()) { queueMicrotask(() => setGuest(true)); return; }
    api<{ account_type: string; roles: string[] }>("/auth/me")
      .then((me) => router.replace(me.account_type === "RETAILER" ? "/retailer" : me.roles.includes("admin") ? "/admin" : "/dashboard"))
      .catch(() => setGuest(true));
  }, [router]);
  return (
    <main className="home-center">
      <div className="card home-hero">
        {/* The logo already shows the name; the heading stays for screen readers and search engines. */}
        {logo && <img className="home-logo" src={logo} alt="" width={600} height={470} />}
        <h1 className={logo ? "sr-only" : undefined}>{t("appName")}</h1>
        <p className="muted">{t("tagline")}</p>
        {guest && (
          <div className="stack home-actions">
            <Link className="btn" href="/login">{t("login")}</Link>
            <Link className="btn secondary" href="/signup">{t("signup")}</Link>
            <Link className="btn secondary caps" href="/discover">📍 {t("discover")}</Link>
          </div>
        )}
      </div>
    </main>
  );
}

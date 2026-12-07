"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, isLoggedIn, logout } from "@/lib/api";
import { useBrandLogo } from "@/lib/brand";
import { useI18n } from "@/lib/i18n";

/** Home (owner request 2026-12-06): the logo in the centre with Login and Sign up below it. A logged-in person
 * goes straight to their own dashboard: shop, admin or user (on the test server: stays, with a dashboard button). */
export default function Home() {
  const { t } = useI18n();
  const logo = useBrandLogo();
  const router = useRouter();
  const [guest, setGuest] = useState<boolean | null>(null);
  const [dash, setDash] = useState<string | null>(null); // test mode: logged in, stays on home with a dashboard button
  useEffect(() => {
    if (!isLoggedIn()) { queueMicrotask(() => setGuest(true)); return; }
    Promise.all([
      api<{ account_type: string; roles: string[] }>("/auth/me"),
      api<{ test_mode: boolean }>("/app-info").catch(() => ({ test_mode: false })),
    ]).then(([me, info]) => {
      const home = me.account_type === "RETAILER" ? "/retailer" : me.roles.includes("admin") ? "/admin" : "/dashboard";
      // Owner request 2026-12-07: on the test server the home page stays (no jump to the dashboard).
      if (info.test_mode) setDash(home);
      else router.replace(home);
    }).catch(() => setGuest(true));
  }, [router]);
  return (
    <main className="home-center">
      <div className="card home-hero">
        {/* The logo already shows the name; the heading stays for screen readers and search engines. */}
        {/* Space for the logo is kept from the first paint, so nothing jumps when it arrives (audit P10-01). */}
        <div className="home-logo-box">
          {logo && <img className="home-logo" src={logo} alt="" width={600} height={470} fetchPriority="high" />}
        </div>
        <h1 className="sr-only">{t("appName")}</h1>
        <p className="muted">{t("tagline")}</p>
        <div className="stack home-actions">
          {dash && (
            <>
              <Link className="btn" href={dash}>{t("home_myDash")}</Link>
              <button type="button" className="btn secondary" onClick={async () => { await logout(); location.reload(); }}>
                {t("logout")}
              </button>
            </>
          )}
          {guest && (
            <>
              <Link className="btn" href="/login">{t("login")}</Link>
              <Link className="btn secondary" href="/signup">{t("signup")}</Link>
              <Link className="btn secondary caps" href="/discover">📍 {t("discover")}</Link>
            </>
          )}
        </div>
      </div>
    </main>
  );
}

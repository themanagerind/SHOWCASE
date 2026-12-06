"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api, isLoggedIn } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { type Lang, LANGS } from "@/lib/messages";

export default function Header() {
  const { lang, setLang, t } = useI18n();
  const [loggedIn, setLoggedIn] = useState(false);
  const pathname = usePathname();
  // Re-check on every navigation: login happens via client-side routing.
  const [isAdmin, setIsAdmin] = useState(false);
  // Shop (retailer) accounts are separate from customer accounts and only see their shop (owner decision 2026-12-06).
  const [shopAccount, setShopAccount] = useState(false);
  useEffect(() => {
    const yes = isLoggedIn();
    setLoggedIn(yes);
    if (yes) {
      api<{ roles: string[]; account_type: string }>("/auth/me").then((me) => {
        setIsAdmin(me.roles.includes("admin"));
        setShopAccount(me.account_type === "RETAILER");
      }).catch(() => {});
    } else { setIsAdmin(false); setShopAccount(false); }
  }, [pathname]);

  function changeLang(l: Lang) {
    setLang(l);
    // Saved to the profile too, so SMS/next login use it (deep audit B7). Best effort.
    if (loggedIn && !shopAccount) api("/customers/me", { method: "PATCH", body: JSON.stringify({ preferred_language: l }) }).catch(() => {});
  }

  return (
    <header className="header">
      {/* No "SHOWCASE" text in the header: the logo carries the name (owner request 2026-12-06). */}
      <nav>
        {/* The home page has its own Login / Sign up buttons: no links here (owner request 2026-12-06). */}
        {pathname === "/" ? null : <>
        {!shopAccount && <Link href="/discover">{t("navDiscover")}</Link>}
        {loggedIn && shopAccount ? (
          <Link href="/retailer">{t("r_myShop")}</Link>
        ) : loggedIn ? (
          <>
            {isAdmin && <Link href="/admin">Admin</Link>}
            <Link href="/bookings">{t("b_nav")}</Link>
            <Link href="/wallet">{t("w_nav")}</Link>
            <Link href="/favourites">{t("navFavourites")}</Link>
            <Link href="/profile">{t("profile")}</Link>
          </>
        ) : (
          <Link href="/login">{t("login")}</Link>
        )}
        </>}
        <select className="lang-select" value={lang} onChange={(e) => changeLang(e.target.value as Lang)} aria-label={t("language")}>
          {LANGS.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
        </select>
      </nav>
    </header>
  );
}

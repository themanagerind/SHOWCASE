"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, isLoggedIn } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { INBOX_POLL_MS, UNREAD_EVENT, unreadCount } from "@/lib/marketChat";
import { usePoll } from "@/lib/poll";
import { type Lang, LANGS } from "@/lib/messages";

export default function Header() {
  const { lang, setLang, t } = useI18n();
  const [loggedIn, setLoggedIn] = useState(false);
  const pathname = usePathname();
  // Re-check on every navigation: login happens via client-side routing.
  const [isRetailer, setIsRetailer] = useState(false);
  const [isAdmin, setIsAdmin] = useState(false);
  const [unread, setUnread] = useState(0);
  // Marketplace unread badge: polled every 30 s while the tab is visible (push notifications come in step 12).
  const checkUnread = useCallback(() => unreadCount().then((r) => setUnread(r.unread)), []);
  useEffect(() => { if (isLoggedIn()) checkUnread().catch(() => {}); }, [pathname, checkUnread]);
  usePoll(checkUnread, INBOX_POLL_MS, loggedIn);
  useEffect(() => {
    const now = () => { checkUnread().catch(() => {}); };
    window.addEventListener(UNREAD_EVENT, now);
    return () => window.removeEventListener(UNREAD_EVENT, now);
  }, [checkUnread]);
  useEffect(() => {
    const yes = isLoggedIn();
    setLoggedIn(yes);
    if (yes) api<{ roles: string[] }>("/auth/me").then((me) => { setIsRetailer(me.roles.includes("retailer")); setIsAdmin(me.roles.includes("admin")); }).catch(() => {});
    else { setIsRetailer(false); setIsAdmin(false); }
  }, [pathname]);

  function changeLang(l: Lang) {
    setLang(l);
    // Saved to the profile too, so SMS/next login use it (deep audit B7). Best effort.
    if (loggedIn) api("/customers/me", { method: "PATCH", body: JSON.stringify({ preferred_language: l }) }).catch(() => {});
  }

  return (
    <header className="header">
      <Link href="/" className="brand">{t("appName")}</Link>
      <nav>
        <Link href="/discover">{t("navDiscover")}</Link>
        {loggedIn ? (
          <>
            {isAdmin && <Link href="/admin">Admin</Link>}
            {isRetailer && <Link href="/retailer">{t("r_myShop")}</Link>}
            <Link href="/bookings">{t("b_nav")}</Link>
            <Link href="/wallet">{t("w_nav")}</Link>
            <Link href="/favourites">{t("navFavourites")}</Link>
            <Link href="/market/chats" className="nav-chats">
              {t("ch_nav")}
              {unread > 0 && (
                <span className="nav-badge" aria-label={t("ch_unreadAria").replace("{n}", String(unread))}>
                  {unread > 99 ? "99+" : unread}
                </span>
              )}
            </Link>
            <Link href="/profile">{t("profile")}</Link>
          </>
        ) : (
          <Link href="/login">{t("login")}</Link>
        )}
        <select className="lang-select" value={lang} onChange={(e) => changeLang(e.target.value as Lang)} aria-label={t("language")}>
          {LANGS.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
        </select>
      </nav>
    </header>
  );
}

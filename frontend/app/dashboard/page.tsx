"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, isLoggedIn, loginPath, type Profile } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

/** The normal user's dashboard (owner request 2026-12-06): everything a shopper uses, one tap away. */
export default function Dashboard() {
  const { t } = useI18n();
  const router = useRouter();
  const [name, setName] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    if (!isLoggedIn()) return router.replace(loginPath("/dashboard"));
    api<{ account_type: string }>("/auth/me").then((me) => {
      if (me.account_type === "RETAILER") return router.replace("/retailer");
      api<Profile>("/customers/me").then((p) => setName(p.name)).catch(() => {});
      setReady(true);
    }).catch(() => {});
  }, [router]);
  if (!ready) return <main className="muted">…</main>;
  const tiles: [string, string, string][] = [
    ["/discover", "📍", t("discover")],
    ["/favourites", "⭐", t("favourites")],
    ["/bookings", "🧾", t("b_nav")],
    ["/wallet", "💰", t("w_nav")],
    ["/market", "🔁", t("mk_title")],
    ["/profile", "👤", t("profile")],
  ];
  return (
    <main className="stack">
      <h1>{t("db_title")}</h1>
      {name && <div className="muted">{name}</div>}
      <div className="tiles">
        {tiles.map(([href, icon, label]) => (
          <Link key={href} href={href} className="tile card"><span className="tile-icon" aria-hidden>{icon}</span>{label}</Link>
        ))}
      </div>
      <div className="note">🏪 {t("r_ownShopCta")}</div>
    </main>
  );
}

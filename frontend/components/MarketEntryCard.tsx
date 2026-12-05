"use client";

import Link from "next/link";
import { useI18n } from "@/lib/i18n";

/** Bottom-of-screen entry to the Community Marketplace (SPEC 4.13): on Nearby (/discover) and Profile. */
export default function MarketEntryCard() {
  const { t } = useI18n();
  return (
    <section className="card stack market-entry" aria-labelledby="market-entry-title">
      <h2 id="market-entry-title">♻️ {t("mk_title")}</h2>
      <p className="muted" style={{ margin: 0 }}>{t("mk_cardText")}</p>
      <div className="row">
        <Link className="btn" href="/market">{t("mk_open")}</Link>
        <Link className="btn secondary" href="/market/new">{t("mk_sell")}</Link>
      </div>
    </section>
  );
}

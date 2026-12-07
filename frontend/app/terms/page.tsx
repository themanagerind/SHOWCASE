"use client";

import Link from "next/link";
import { fill } from "@/lib/bookings";
import { useI18n } from "@/lib/i18n";
import { useLegal } from "@/lib/legal";

const PARTS = [
  ["tc_accountH", "tc_account"], ["tc_pointsH", "tc_points"], ["tc_bookingH", "tc_booking"],
  ["tc_shopsH", "tc_shops"], ["tc_marketH", "tc_market"], ["tc_plansH", "tc_plans"], ["tc_misuseH", "tc_misuse"],
] as const;

/** Terms of use, plain-language summary (owner decisions 2026-12-07: lawyer writes the final text; plan fees are
 * not refunded). Every rule here is the app's real behaviour (SPEC 4.4, 4.5, 5). */
export default function Terms() {
  const { t } = useI18n();
  const legal = useLegal();
  return (
    <main className="stack">
      <div className="card stack">
        <h1>{t("tc_title")}</h1>
        <div className="banner info">{t("tc_draft")}</div>
        {PARTS.map(([h, p]) => (
          <section key={h} className="stack">
            <h2>{t(h)}</h2>
            <p>{t(p)}</p>
          </section>
        ))}
        <section className="stack">
          <h2>{t("tc_contactH")}</h2>
          <p><Link href="/privacy">{t("tc_contact")}</Link></p>
          {legal?.company_set && legal.company_city && <p>{fill(t("tc_court"), { city: legal.company_city })}</p>}
          {legal?.company_set && <p className="muted">{legal.company_name}, {legal.company_address}</p>}
        </section>
      </div>
    </main>
  );
}

"use client";

import { useI18n } from "@/lib/i18n";
import { useLegal } from "@/lib/legal";

/** About SHOWCASE (owner request 2026-12-07). Company details come from admin Settings -> Company details. */
export default function About() {
  const { t } = useI18n();
  const legal = useLegal();
  return (
    <main className="stack">
      <div className="card stack">
        <h1>{t("ab_title")}</h1>
        <p>{t("ab_intro")}</p>
        <section className="stack">
          <h2>{t("ab_howH")}</h2>
          <ol className="legal-list">
            <li>{t("ab_how1")}</li>
            <li>{t("ab_how2")}</li>
            <li>{t("ab_how3")}</li>
          </ol>
        </section>
        <section className="stack">
          <h2>{t("ab_shopsH")}</h2>
          <p>{t("ab_shops")}</p>
        </section>
        <section className="stack">
          <h2>{t("ab_companyH")}</h2>
          {legal?.company_set ? (
            <p>
              <b>{legal.company_name}</b><br />{legal.company_address}
              {legal.company_email && <><br /><a href={`mailto:${legal.company_email}`}>{legal.company_email}</a></>}
            </p>
          ) : <p className="muted">{t("ab_companyTbd")}</p>}
        </section>
      </div>
    </main>
  );
}

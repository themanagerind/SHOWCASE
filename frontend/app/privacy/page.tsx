"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

type Legal = { grievance_name: string; grievance_email: string; grievance_phone: string; grievance_set: boolean };

/** DPDP Act 2023 (audit P6-01): plain-language privacy notice. The final legal text is for the owner's lawyer;
 * the grievance officer comes from admin Settings and shows "to be announced" until it is filled. */
export default function Privacy() {
  const { t } = useI18n();
  const [legal, setLegal] = useState<Legal | null>(null);
  useEffect(() => { api<Legal>("/legal").then(setLegal, () => setLegal(null)); }, []);
  // Owner request 2026-12-07: say that shops get interest-based suggestions, and that no ad company gets data.
  const parts = [
    ["pr_collectH", ["pr_collect"]], ["pr_whyH", ["pr_why", "pr_noAds"]], ["pr_shareH", ["pr_share", "pr_interest"]],
    ["pr_rightsH", ["pr_rights"]],
  ] as const;
  return (
    <main className="stack">
      <div className="card stack">
        <h1>{t("pr_title")}</h1>
        <div className="banner info">{t("pr_draft")}</div>
        {parts.map(([h, ps]) => (
          <section key={h} className="stack">
            <h2>{t(h)}</h2>
            {ps.map((k) => <p key={k}>{t(k)}</p>)}
          </section>
        ))}
        <section className="stack">
          <h2>{t("pr_contactH")}</h2>
          {legal?.grievance_set ? (
            <p>
              {legal.grievance_name}
              {legal.grievance_email && <><br /><a href={`mailto:${legal.grievance_email}`}>{legal.grievance_email}</a></>}
              {legal.grievance_phone && <><br /><a href={`tel:${legal.grievance_phone.replace(/[ -]/g, "")}`}>{legal.grievance_phone}</a></>}
            </p>
          ) : <p className="muted">{t("pr_contactTbd")}</p>}
        </section>
      </div>
    </main>
  );
}

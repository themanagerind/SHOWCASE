"use client";

import Link from "next/link";
import { useI18n } from "@/lib/i18n";

/** Shown with HTTP 404 for unknown pages and shop links. */
export default function NotFound() {
  const { t } = useI18n();
  return (
    <main className="stack">
      <div className="card stack">
        <div>{t("shopNotFound")}</div>
        <Link className="btn" href="/discover">{t("discover")}</Link>
      </div>
    </main>
  );
}

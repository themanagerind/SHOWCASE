"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useI18n } from "@/lib/i18n";

/** About · Terms · Privacy at the bottom of public and customer pages (owner request 2026-12-07). */
export default function LegalFooter() {
  const { t } = useI18n();
  const path = usePathname();
  if (path.startsWith("/admin")) return null;
  return (
    <footer className="legal-footer">
      <Link href="/about">{t("ft_about")}</Link>
      <span aria-hidden="true">·</span>
      <Link href="/terms">{t("ft_terms")}</Link>
      <span aria-hidden="true">·</span>
      <Link href="/privacy">{t("ft_privacy")}</Link>
    </footer>
  );
}

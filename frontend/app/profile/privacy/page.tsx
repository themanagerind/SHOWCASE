"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { isLoggedIn } from "@/lib/api";
import PrivacyCard from "@/components/PrivacyCard";
import { useI18n } from "@/lib/i18n";

/** Profile -> Account & privacy (owner request 2026-12-07): data download and account deletion, one tap away. */
export default function AccountPrivacy() {
  const { t } = useI18n();
  const router = useRouter();
  const [ok, setOk] = useState(false);
  useEffect(() => {
    if (!isLoggedIn()) router.replace(`/login?next=${encodeURIComponent("/profile/privacy")}`);
    else setOk(true); // eslint-disable-line react-hooks/set-state-in-effect
  }, [router]);
  if (!ok) return null;
  return (
    <main className="stack">
      <Link className="note" href="/profile">← {t("profile")}</Link>
      <h1>{t("pv_settings")}</h1>
      <PrivacyCard />
    </main>
  );
}

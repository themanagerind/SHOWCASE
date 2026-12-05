"use client";

import { useEffect, useState } from "react";
import { API_URL } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

/** Staging server: a strip on every page so nobody mistakes it for the real app (no real SMS or money). */
export default function TestModeBanner() {
  const { t } = useI18n();
  const [on, setOn] = useState(false);
  useEffect(() => {
    fetch(`${API_URL}/app-info`).then((r) => (r.ok ? r.json() : null)).then((d) => setOn(!!d?.test_mode)).catch(() => {});
  }, []);
  if (!on) return null;
  return <div className="test-mode" role="status">{t("testModeBanner")}</div>;
}

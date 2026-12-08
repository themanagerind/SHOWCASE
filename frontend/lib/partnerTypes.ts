"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { MessageKey } from "@/lib/messages";

/** Partner types (SPEC 3, owner decisions 2026-12-08). Built-in types (with a code) show in the reader's language;
 * types a SUPER_ADMIN added or renamed show their own name everywhere. */
export type PartnerType = { id: string; code: string | null; name: string };

const BUILT_IN = new Set(["PRODUCT", "SERVICES", "MANUFACTURER"]);

export function partnerTypeLabel(p: { code: string | null; name: string }, t: (k: MessageKey) => string): string {
  return p.code && BUILT_IN.has(p.code) ? t(`pt_${p.code}` as MessageKey) : p.name;
}

/** The types a Partner can choose now (hidden ones are left out by the server). */
export function usePartnerTypes(): PartnerType[] | null {
  const [types, setTypes] = useState<PartnerType[] | null>(null);
  useEffect(() => { api<PartnerType[]>("/retailers/partner-types").then(setTypes, () => setTypes([])); }, []);
  return types;
}

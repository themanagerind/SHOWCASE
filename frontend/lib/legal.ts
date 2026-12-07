"use client";

import { useEffect, useState } from "react";
import { api } from "./api";

/** Public contact details for About / Terms / Privacy, filled by the owner in admin Settings (GET /legal). */
export type Legal = {
  grievance_name: string; grievance_email: string; grievance_phone: string; grievance_set: boolean;
  support_whatsapp_url: string | null; support_phone: string | null;
  company_name: string; company_address: string; company_email: string; company_city: string; company_set: boolean;
};

export function useLegal(): Legal | null {
  const [legal, setLegal] = useState<Legal | null>(null);
  useEffect(() => { api<Legal>("/legal").then(setLegal, () => setLegal(null)); }, []);
  return legal;
}

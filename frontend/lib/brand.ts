"use client";

import { useEffect, useState } from "react";
import { api } from "./api";

export const DEFAULT_LOGO = "/logos/gadgets.webp"; // WebP: ~54 KB instead of ~230 KB PNG (audit P10-01)
const KEY = "showcase.logo"; // remembered so the next page shows the right logo at once

/** The SHOWCASE logo chosen by the platform owner in admin Settings (owner request 2026-12-06). */
export function useBrandLogo(): string | null {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    let cached: string | null = null;
    try { cached = localStorage.getItem(KEY)?.replace(/\.png$/, ".webp") ?? null; } catch { /* ignore */ }
    setSrc(cached ?? DEFAULT_LOGO); // eslint-disable-line react-hooks/set-state-in-effect
    api<{ logo_url: string }>("/brand").then((b) => {
      setSrc(b.logo_url);
      try { localStorage.setItem(KEY, b.logo_url); } catch { /* ignore */ }
    }).catch(() => {});
  }, []);
  return src;
}

export function rememberLogo(url: string) {
  try { localStorage.setItem(KEY, url); } catch { /* ignore */ }
}

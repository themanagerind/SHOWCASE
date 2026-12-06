"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

const FALLBACK = "/logos/gadgets.png";
const KEY = "showcase.logo"; // remembered so the next page shows the right logo at once

/**
 * The SHOWCASE logo as a faint watermark on every retailer and admin dashboard page (owner request 2026-12-06).
 * Which logo is chosen by the platform owner in admin Settings. Purely decorative: hidden from screen readers,
 * never catches taps, and shows nothing if the image cannot load.
 */
export default function BrandWatermark() {
  const [src, setSrc] = useState<string | null>(null);
  const [missing, setMissing] = useState(false);
  useEffect(() => {
    let cached: string | null = null;
    try { cached = localStorage.getItem(KEY); } catch { /* ignore */ }
    setSrc(cached ?? FALLBACK); // eslint-disable-line react-hooks/set-state-in-effect
    api<{ logo_url: string }>("/brand").then((b) => {
      setSrc(b.logo_url);
      try { localStorage.setItem(KEY, b.logo_url); } catch { /* ignore */ }
    }).catch(() => {});
  }, []);
  if (!src || missing) return null;
  return (
     
    <img src={src} alt="" aria-hidden="true" className="brand-watermark" onError={() => setMissing(true)} />
  );
}

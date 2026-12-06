"use client";

import { useState } from "react";
import { useBrandLogo } from "@/lib/brand";

/**
 * The SHOWCASE logo as a faint watermark on every retailer and admin dashboard page (owner request 2026-12-06).
 * Which logo is chosen by the platform owner in admin Settings. Purely decorative: hidden from screen readers,
 * never catches taps, and shows nothing if the image cannot load.
 */
export default function BrandWatermark() {
  const src = useBrandLogo();
  const [missing, setMissing] = useState(false);
  if (!src || missing) return null;
  return (
     
    <img src={src} alt="" aria-hidden="true" className="brand-watermark" onError={() => setMissing(true)} />
  );
}

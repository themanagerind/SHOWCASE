"use client";

import { useState } from "react";

/**
 * The SHOWCASE logo as a faint watermark on every retailer and admin dashboard page (owner request 2026-12-06).
 * Purely decorative: hidden from screen readers and never catches taps. Shows nothing until
 * `public/logo.png` exists.
 */
export default function BrandWatermark() {
  const [missing, setMissing] = useState(false);
  if (missing) return null;
  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img src="/logo.png" alt="" aria-hidden="true" className="brand-watermark" onError={() => setMissing(true)} />
  );
}

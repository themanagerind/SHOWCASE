"use client";

import Link from "next/link";
import { useI18n } from "@/lib/i18n";
import { kmLabel, type ListingCard as Card, mediaUrl, priceLabel } from "@/lib/market";

export default function ListingCard({ l, showStatus = false }: { l: Card; showStatus?: boolean }) {
  const { t } = useI18n();
  const img = mediaUrl(l.photo_url);
  const km = kmLabel(l.distance_km, t);
  return (
    <Link className="card mk-card" href={`/market/${l.id}`}>
      {img ? <img className="mk-img" src={img} alt="" loading="lazy" /> : <div className="mk-img" />}
      <div className="mk-body">
        <span className={`mk-price ${l.price_paise === 0 ? "free" : ""}`}>{priceLabel(l.price_paise, t)}</span>
        <span className="mk-title">{l.title}</span>
        <span className="muted" style={{ fontSize: 13 }}>
          <span className="cap">{[l.locality, l.city].filter(Boolean).join(", ")}</span>{km && ` · ${km}`}
        </span>
        {showStatus && <span><span className={`mk-status ${l.status}`}>{t(`mk_status_${l.status}`)}</span></span>}
      </div>
    </Link>
  );
}

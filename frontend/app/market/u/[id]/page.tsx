"use client";

import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import ListingCard from "@/components/ListingCard";
import { PageLoading } from "@/components/LoadError";
import { api, ApiError, isLoggedIn } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type { MarketProfile } from "@/lib/market";
import Avatar from "@/components/MarketAvatar";

export default function MarketProfilePage() {
  const { t } = useI18n();
  const router = useRouter();
  const { id } = useParams<{ id: string }>();
  const [p, setP] = useState<MarketProfile | null>(null);
  const [failed, setFailed] = useState(false);
  const [gone, setGone] = useState(false);

  useEffect(() => {
    if (!isLoggedIn()) {
      router.replace(`/login?next=${encodeURIComponent(`/market/u/${id}`)}`);
      return;
    }
    api<MarketProfile>(`/market/users/${id}`).then(setP, (e) => {
      if (e instanceof ApiError && (e.status === 404 || e.status === 422)) setGone(true);
      else setFailed(true);
    });
  }, [id, router]);

  if (gone) return <main className="card">{t("mk_profileNotFound")}</main>;
  if (!p) return <PageLoading failed={failed} />;
  const since = new Date(p.member_since).toLocaleDateString(undefined, { month: "short", year: "numeric" });
  return (
    <main className="stack">
      <div className="card fav">
        <Avatar name={p.name} url={p.photo_url} size={72} />
        <div className="info">
          <h1 style={{ margin: 0, textTransform: "none" }}>{p.name}</h1>
          {p.city && <div className="muted cap">📍 {p.city}</div>}
          <div className="muted">{t("mk_memberSince").replace("{date}", since)}</div>
          <div className="muted">{t("mk_soldCount").replace("{n}", String(p.sold_count))}</div>
        </div>
      </div>
      <h2>{t("mk_activeListings")}</h2>
      {p.listings.length === 0 ? (
        <div className="card muted">{t("mk_empty")}</div>
      ) : (
        <div className="mk-grid">{p.listings.map((l) => <ListingCard key={l.id} l={l} />)}</div>
      )}
    </main>
  );
}

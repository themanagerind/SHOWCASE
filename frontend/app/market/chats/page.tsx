"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { PageLoading } from "@/components/LoadError";
import Avatar from "@/components/MarketAvatar";
import { isLoggedIn } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { mediaUrl, priceLabel } from "@/lib/market";
import { INBOX_POLL_MS, inbox, type InboxItem, preview, timeLabel } from "@/lib/marketChat";
import { usePoll } from "@/lib/poll";

/** Marketplace inbox (SPEC 4.13, step 9b): every chat as buyer or seller, newest first. */
export default function ChatsPage() {
  const { t } = useI18n();
  const router = useRouter();
  const [items, setItems] = useState<InboxItem[] | null>(null);
  const [failed, setFailed] = useState(false);

  const load = useCallback(() => inbox().then(setItems), []);

  useEffect(() => {
    if (!isLoggedIn()) {
      router.replace(`/login?next=${encodeURIComponent("/market/chats")}`);
      return;
    }
    load().catch(() => setFailed(true));
  }, [load, router]);
  usePoll(load, INBOX_POLL_MS, items !== null);

  if (!items) return <PageLoading failed={failed} />;

  return (
    <main className="stack">
      <h1>{t("ch_title")}</h1>
      {items.length === 0 ? (
        <div className="card stack">
          <p style={{ margin: 0 }}>{t("ch_empty")}</p>
          <Link className="btn" href="/market">{t("mk_open")}</Link>
        </div>
      ) : (
        <ul className="ch-inbox" aria-label={t("ch_title")}>
          {items.map((it) => {
            const photo = mediaUrl(it.listing.photo_url);
            return (
              <li key={it.id}>
                <Link href={`/market/chats/${it.id}`} className={`card ch-row ${it.unread ? "unread" : ""}`}>
                  {photo ? <img className="ch-thumb" src={photo} alt="" /> : <Avatar name={it.other.name} url={it.other.photo_url} size={52} />}
                  <div className="ch-row-body">
                    <div className="ch-row-top">
                      <span className="ch-name">{it.other.name}</span>
                      <span className="muted ch-time">{timeLabel(it.last_message_at)}</span>
                    </div>
                    <div className="muted ch-item">
                      {it.i_am_seller ? t("ch_selling") : t("ch_buying")} · {it.listing.title} · {priceLabel(it.listing.price_paise, t)}
                    </div>
                    <div className="ch-row-top">
                      <span className="ch-preview">{it.blocked ? t("ch_blockedShort") : preview(it, t)}</span>
                      {it.unread > 0 && (
                        <span className="ch-count" aria-label={t("ch_unreadAria").replace("{n}", String(it.unread))}>
                          {it.unread > 99 ? "99+" : it.unread}
                        </span>
                      )}
                    </div>
                  </div>
                </Link>
              </li>
            );
          })}
        </ul>
      )}
      <p className="note">{t("ch_deleteNote")}</p>
    </main>
  );
}

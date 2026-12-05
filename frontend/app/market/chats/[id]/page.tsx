"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { PageLoading } from "@/components/LoadError";
import Avatar from "@/components/MarketAvatar";
import { ApiError, isLoggedIn } from "@/lib/api";
import { errorKey } from "@/lib/errors";
import { useI18n } from "@/lib/i18n";
import { mediaUrl, priceLabel } from "@/lib/market";
import {
  answerRequest, block, type Chat, CHAT_POLL_MS, eventText, getChat, looksLikeLink, markRead, MAX_MESSAGE,
  requestNumber, sendMessage, shareNumber, timeLabel, unblock,
} from "@/lib/marketChat";
import { usePoll } from "@/lib/poll";

/** One marketplace chat (SPEC 4.13, step 9b): messages, number sharing, block. Polls every 5 s while visible. */
export default function ChatPage() {
  const { t } = useI18n();
  const router = useRouter();
  const { id } = useParams<{ id: string }>();
  const [chat, setChat] = useState<Chat | null>(null);
  const [failed, setFailed] = useState(false);
  const [gone, setGone] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const lastId = useRef<string | null>(null);

  const apply = useCallback((c: Chat, append: boolean) => {
    setChat((prev) => {
      if (!append || !prev) return c;
      const seen = new Set(prev.messages.map((m) => m.id));
      return { ...c, has_older: prev.has_older, messages: [...prev.messages, ...c.messages.filter((m) => !seen.has(m.id))] };
    });
    const last = c.messages[c.messages.length - 1];
    if (last) lastId.current = last.id;
  }, []);

  const load = useCallback(async () => {
    try {
      apply(await getChat(id), false);
      markRead(id).catch(() => {});
    } catch (e) {
      if (e instanceof ApiError && (e.status === 404 || e.status === 422)) setGone(true);
      else setFailed(true);
    }
  }, [apply, id]);

  const poll = useCallback(async () => {
    const c = await getChat(id, lastId.current ?? undefined);
    apply(c, true);
    if (c.messages.some((m) => !m.mine)) markRead(id).catch(() => {});
  }, [apply, id]);

  useEffect(() => {
    if (!isLoggedIn()) {
      router.replace(`/login?next=${encodeURIComponent(`/market/chats/${id}`)}`);
      return;
    }
    load();
  }, [id, load, router]);
  usePoll(poll, CHAT_POLL_MS, chat !== null);

  const count = chat?.messages.length ?? 0;
  useEffect(() => { endRef.current?.scrollIntoView({ block: "end" }); }, [count]);

  async function run(fn: () => Promise<Chat | void>) {
    setBusy(true);
    setMsg(null);
    try {
      const c = await fn();
      if (c) apply(c, false);
      else await poll();
    } catch (e) {
      setMsg(t(errorKey(e)));
    } finally {
      setBusy(false);
    }
  }

  async function send(e: FormEvent) {
    e.preventDefault();
    const body = text.trim();
    if (!body || busy) return;
    if (looksLikeLink(body)) { setMsg(t("ch_linkNotAllowed")); return; }
    setBusy(true);
    setMsg(null);
    try {
      await sendMessage(id, body);
      setText("");
      await poll();
    } catch (err) {
      setMsg(t(errorKey(err)));
    } finally {
      setBusy(false);
    }
  }

  if (gone) {
    return (
      <main className="card stack">
        <p>{t("ch_notFound")}</p>
        <Link className="btn secondary" href="/market/chats">{t("ch_title")}</Link>
      </main>
    );
  }
  if (!chat) return <PageLoading failed={failed} onRetry={() => { setFailed(false); load(); }} />;

  const name = chat.other.name;
  const photo = mediaUrl(chat.listing.photo_url);
  const canAskAt = chat.can_request_at ? new Date(chat.can_request_at) : null;
  const waitToAsk = canAskAt !== null && canAskAt > new Date();

  return (
    <main className="stack ch-page">
      <div className="card ch-head">
        <Link href={`/market/${chat.listing.id}`} className="ch-head-item">
          {photo ? <img className="ch-thumb" src={photo} alt="" /> : null}
          <div style={{ minWidth: 0 }}>
            <div className="ch-name">{chat.listing.title}</div>
            <div className="muted">
              {priceLabel(chat.listing.price_paise, t)}
              {chat.listing.status !== "ACTIVE" && <> · <span className={`mk-status ${chat.listing.status}`}>{t(`mk_status_${chat.listing.status}`)}</span></>}
            </div>
          </div>
        </Link>
        <Link href={`/market/u/${chat.other.id}`} className="ch-head-person">
          <Avatar name={name} url={chat.other.photo_url} size={32} />
          <span>{name} · {chat.i_am_seller ? t("ch_buyer") : t("mk_seller")}</span>
        </Link>
      </div>

      {chat.other_phone && (
        <div className="card ch-phone" role="status">
          <span>{t("ch_theirNumber").replace("{name}", name)} <strong>{chat.other_phone}</strong></span>
          <a className="btn small" href={`tel:${chat.other_phone}`}>📞 {t("ch_call")}</a>
        </div>
      )}

      {chat.incoming_request && !chat.blocked && (
        <div className="card stack ch-request" role="status">
          <span>{t("ch_incoming").replace("{name}", name)}</span>
          <div className="row">
            <button className="btn" disabled={busy}
              onClick={() => confirm(t("ch_shareConfirm").replace("{name}", name))
                && run(() => answerRequest(id, chat.incoming_request!.id, true))}>{t("ch_shareNumber")}</button>
            <button className="btn secondary" disabled={busy}
              onClick={() => run(() => answerRequest(id, chat.incoming_request!.id, false))}>{t("ch_decline")}</button>
          </div>
        </div>
      )}

      <section className="ch-log" aria-live="polite" aria-label={t("ch_messagesAria")}>
        {chat.has_older && <p className="note ch-event">{t("ch_olderHidden")}</p>}
        {chat.messages.map((m) => m.kind === "TEXT" ? (
          <div key={m.id} className={`ch-bubble ${m.mine ? "mine" : ""}`}>
            <span className="ch-text">{m.body}</span>
            <span className="ch-meta">{timeLabel(m.created_at)}</span>
          </div>
        ) : (
          <p key={m.id} className="ch-event">{eventText(m.kind, m.mine, name, t)} · {timeLabel(m.created_at)}</p>
        ))}
        <div ref={endRef} />
      </section>

      {chat.blocked ? (
        <div className="card stack">
          <p style={{ margin: 0 }}>{chat.blocked_by_me ? t("ch_blockedByMe").replace("{name}", name) : t("ch_blocked")}</p>
          {chat.blocked_by_me && (
            <button className="btn secondary" disabled={busy} onClick={() => run(() => unblock(chat.other.id))}>{t("ch_unblock")}</button>
          )}
        </div>
      ) : (
        <>
          <form className="ch-compose" onSubmit={send}>
            <label className="sr-only" htmlFor="ch-text">{t("ch_typePh")}</label>
            <textarea id="ch-text" rows={2} maxLength={MAX_MESSAGE} value={text} placeholder={t("ch_typePh")}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }} />
            <button className="btn" disabled={busy || !text.trim()}>{t("ch_send")}</button>
          </form>
          {msg && <div className="error" role="alert">{msg}</div>}
          <div className="card stack">
            {chat.my_number_shared ? (
              <p className="note" style={{ margin: 0 }}>✅ {t("ch_mySharedNote").replace("{name}", name)}</p>
            ) : (
              <button className="btn secondary" disabled={busy}
                onClick={() => confirm(t("ch_shareConfirm").replace("{name}", name)) && run(() => shareNumber(id))}>
                📞 {t("ch_shareNumber")}
              </button>
            )}
            {!chat.other_phone && (chat.outgoing_request_pending ? (
              <p className="note" style={{ margin: 0 }}>⏳ {t("ch_requestPending").replace("{name}", name)}</p>
            ) : waitToAsk ? (
              <p className="note" style={{ margin: 0 }}>{t("ch_askAgainAt").replace("{time}", canAskAt!.toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }))}</p>
            ) : (
              <button className="btn secondary" disabled={busy} onClick={() => run(() => requestNumber(id))}>{t("ch_requestNumber")}</button>
            ))}
            <p className="note" style={{ margin: 0 }}>{t("ch_numberPrivacy")}</p>
          </div>
        </>
      )}

      <div className="card note mk-safety">🛡️ {t("mk_safety")}</div>
      {!chat.blocked_by_me && (
        <button className="linkbtn" disabled={busy}
          onClick={() => confirm(t("ch_blockConfirm").replace("{name}", name)) && run(() => block(chat.other.id))}>
          🚫 {t("ch_block").replace("{name}", name)}
        </button>
      )}
    </main>
  );
}

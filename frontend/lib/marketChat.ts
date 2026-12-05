// Community Marketplace chat, number sharing and block, step 9b (SPEC 4.13).
import { api } from "@/lib/api";
import type { ListingCard, Seller } from "@/lib/market";
import type { MessageKey } from "@/lib/messages";

export const MAX_MESSAGE = 1000;
export const INBOX_POLL_MS = 30_000; // unread badge (owner decision: polling now, push in step 12)
export const CHAT_POLL_MS = 5_000; // an open chat

export type MessageKind = "TEXT" | "NUMBER_SHARED" | "NUMBER_REQUESTED" | "REQUEST_ACCEPTED" | "REQUEST_DECLINED";
export type ChatMessage = { id: string; mine: boolean; kind: MessageKind; body: string | null; created_at: string };

export type Chat = {
  id: string;
  listing: ListingCard;
  other: Seller;
  i_am_seller: boolean;
  messages: ChatMessage[];
  has_older: boolean;
  my_number_shared: boolean;
  other_phone: string | null;
  incoming_request: { id: string; created_at: string } | null;
  outgoing_request_pending: boolean;
  can_request_at: string | null;
  blocked_by_me: boolean;
  blocked: boolean;
};

export type InboxItem = {
  id: string;
  listing: ListingCard;
  other: Seller;
  i_am_seller: boolean;
  last_kind: MessageKind | null;
  last_body: string | null;
  last_mine: boolean;
  last_message_at: string;
  unread: number;
  blocked: boolean;
};

export type Blocked = { person: Seller; blocked_at: string };

export const startChat = (listingId: string, text: string) =>
  api<Chat>(`/market/listings/${listingId}/chats`, { method: "POST", body: JSON.stringify({ text }) });
export const getChat = (id: string, after?: string) =>
  api<Chat>(`/market/chats/${id}${after ? `?after=${after}` : ""}`);
export const sendMessage = (id: string, text: string) =>
  api<ChatMessage>(`/market/chats/${id}/messages`, { method: "POST", body: JSON.stringify({ text }) });
export const UNREAD_EVENT = "showcase:unread";
/** Marks the chat read, then tells the header to refresh its badge now rather than at the next 30 s poll. */
export const markRead = (id: string) =>
  api<void>(`/market/chats/${id}/read`, { method: "POST" }).then(() => { window.dispatchEvent(new Event(UNREAD_EVENT)); });
export const shareNumber = (id: string) => api<Chat>(`/market/chats/${id}/share-number`, { method: "POST" });
export const requestNumber = (id: string) => api<Chat>(`/market/chats/${id}/request-number`, { method: "POST" });
export const answerRequest = (id: string, rid: string, accept: boolean) =>
  api<Chat>(`/market/chats/${id}/number-requests/${rid}/${accept ? "accept" : "decline"}`, { method: "POST" });
export const unreadCount = () => api<{ unread: number }>("/market/chats/unread");
export const inbox = () => api<InboxItem[]>("/market/chats");
export const blocks = () => api<Blocked[]>("/market/blocks");
export const block = (customerId: string) => api<void>(`/market/users/${customerId}/block`, { method: "POST" });
export const unblock = (customerId: string) => api<void>(`/market/users/${customerId}/block`, { method: "DELETE" });

/** The server's link check (market_chat_service.LINK), run early so the person does not lose what they typed. */
const TLDS = "com|in|net|org|io|co|me|ly|xyz|app|link|info|biz|shop|site|online|store|top|club|live|page|ai|gl|to|"
  + "gg|tk|ml|ga|cf|cc|ws|us|uk|eu|tv|pw|icu|vip|win|bid|loan|work|click|gov|edu|tech|cloud|dev";
const LINK = new RegExp(
  "(?:https?://|hxxps?://|www\\.|wa\\.me/|t\\.me/|bit\\.ly/)"
  + "|\\b[a-z0-9][a-z0-9-]{0,62}(?:\\s*\\.\\s*[a-z0-9-]{1,63})*\\s*\\.\\s*(?:" + TLDS + ")\\b(?:/|\\s|$|[?#:,.!)])",
  "i",
);
export const looksLikeLink = (s: string) => LINK.test(`${s} `);

/** Text for the small system lines (number shared, requested, …) from the reader's point of view. */
export function eventText(kind: MessageKind, mine: boolean, name: string, t: (k: MessageKey) => string) {
  const key = `ch_ev_${kind}_${mine ? "me" : "other"}` as MessageKey;
  return t(key).replace("{name}", name);
}

/** Inbox preview line: the last message, or what happened. */
export function preview(it: InboxItem, t: (k: MessageKey) => string) {
  if (!it.last_kind) return "";
  if (it.last_kind === "TEXT") return `${it.last_mine ? t("ch_you") : ""}${it.last_body ?? ""}`;
  return eventText(it.last_kind, it.last_mine, it.other.name, t);
}

export function timeLabel(iso: string) {
  const d = new Date(iso);
  const now = new Date();
  return d.toDateString() === now.toDateString()
    ? d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })
    : d.toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

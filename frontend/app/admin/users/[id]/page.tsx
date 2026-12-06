"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import AdminNav from "@/components/AdminNav";
import { api, rupees } from "@/lib/api";
import { type AdminCustomer, adminError, dt, useAdminGate, useIsSuperAdmin } from "@/lib/admin";

type Detail = {
  customer: AdminCustomer;
  contact_consent: boolean;
  language: string;
  last_login_at: string | null;
  shops: { slug: string; shop_name: string; source: string; is_favourite: boolean; joined_at: string }[];
  bookings: { booking_no: string; product_name: string; status: string; price_paise: number; discount_paise: number; created_at: string; shop_name: string }[];
  market: { active: number; sold: number };
  retailer: {
    is_retailer: boolean;
    shop: { id: string; slug: string; shop_name: string; approval_status: string } | null;
    blockers: string[];
  };
};

const BLOCKERS: Record<string, string> = {
  is_admin: "This person is an admin. An admin cannot be a retailer.",
  open_bookings: "This user has open bookings. They must be bought, cancelled or expired first.",
  active_listings: "This user has items for sale in the marketplace. They must be sold or removed first.",
};

/** Admin: one user. View only, except that a SUPER_ADMIN makes a user a retailer or takes that back
 * (owner decisions 2026-12-06). */
export default function AdminUser() {
  const ok = useAdminGate();
  const { id } = useParams<{ id: string }>();
  const [d, setD] = useState<Detail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionErr, setActionErr] = useState<string | null>(null);
  const isSuper = useIsSuperAdmin(ok);
  const load = () => api<Detail>(`/admin/customers/${id}`).then(setD, (e) => setErr(adminError(e)));
  useEffect(() => { if (ok) load(); }, [ok, id]); // eslint-disable-line react-hooks/exhaustive-deps

  async function setRetailer(make: boolean) {
    const msg = make
      ? "Make this user a retailer?\n\nFrom their next login they go straight to the shop dashboard and fill in the shop details. "
        + "Their shopping account (points, history) is kept but not used while they are a retailer."
      : "Take the retailer role back?\n\nThe shop is hidden at once (nothing is deleted) and they log in as a normal user again.";
    if (!window.confirm(msg)) return;
    setBusy(true);
    setActionErr(null);
    try {
      await api(`/admin/customers/${id}/${make ? "make-retailer" : "remove-retailer"}`, { method: "POST" });
      await load();
    } catch (e) {
      setActionErr(adminError(e));
    } finally {
      setBusy(false);
    }
  }

  if (!ok || (!d && !err)) return <main className="wide"><div className="card">Loading…</div></main>;
  if (!d) return <main className="stack wide"><AdminNav /><div className="banner warn">{err}</div></main>;
  const c = d.customer;
  return (
    <main className="stack wide">
      <AdminNav />
      <Link className="note" href="/admin/users">← All users</Link>
      <div className="card stack">
        <h1>{c.name || "(no name yet)"}</h1>
        <div>{c.phone}</div>
        <div className="note">
          <span className="cap">{c.city || "—"}</span> {c.pincode || ""} · joined {dt(c.joined_at)} · last login {dt(d.last_login_at)}
          · language {d.language.toUpperCase()}
        </div>
        <div className="note">
          Came {c.signup_source === "THE_MANAGER" ? "from THE-MANAGER" : "directly"} · shops may contact: {d.contact_consent ? "yes" : "no"}
        </div>
      </div>
      <div className="card stack">
        <h2>Retailer</h2>
        {d.retailer.is_retailer ? (
          <div className="banner info">
            This user is a <b>retailer</b>: login opens the shop dashboard.{" "}
            {d.retailer.shop
              ? <>Shop: <Link href={`/admin/retailers/${d.retailer.shop.id}`}>{d.retailer.shop.shop_name}</Link> (/{d.retailer.shop.slug})</>
              : "Shop details not filled in yet."}
          </div>
        ) : (
          <div className="note">
            Normal user.{d.retailer.shop && <> Old shop <b>{d.retailer.shop.shop_name}</b> is {d.retailer.shop.approval_status.toLowerCase()} (hidden).</>}
          </div>
        )}
        {!d.retailer.is_retailer && d.retailer.blockers.map((b) => <div key={b} className="banner warn">{BLOCKERS[b] ?? b}</div>)}
        {!d.retailer.is_retailer && c.wallet_paise > 0 && d.retailer.blockers.length === 0 && (
          <div className="note">They have {rupees(c.wallet_paise)} in wallet points. The points stay saved but cannot be used while they are a retailer.</div>
        )}
        {isSuper ? (
          d.retailer.is_retailer
            ? <button className="btn secondary" disabled={busy} onClick={() => setRetailer(false)}>Remove retailer role</button>
            : <button className="btn" disabled={busy || d.retailer.blockers.length > 0} onClick={() => setRetailer(true)}>Make retailer</button>
        ) : <div className="note">Only a SUPER_ADMIN can make a user a retailer.</div>}
        {actionErr && <div className="error">{actionErr}</div>}
      </div>
      <div className="stats">
        <div className="stat"><div className="num">{rupees(c.wallet_paise)}</div><div className="lbl">Wallet points</div></div>
        <div className="stat"><div className="num">{c.shops_joined}</div><div className="lbl">Shops joined</div></div>
        <div className="stat"><div className="num">{c.bookings}</div><div className="lbl">Bookings</div></div>
        <div className="stat"><div className="num">{d.market.active} / {d.market.sold}</div><div className="lbl">Marketplace: on sale / sold</div></div>
      </div>
      <div className="card stack">
        <h2>Shops</h2>
        {d.shops.length === 0 ? <div className="muted">Not joined any shop yet.</div> : d.shops.map((s) => (
          <div key={s.slug} className="note">
            <b>{s.shop_name}</b> (/{s.slug}) · via {s.source} · {s.is_favourite ? "favourite" : "removed from favourites"} · {dt(s.joined_at)}
          </div>
        ))}
      </div>
      <div className="card stack">
        <h2>Recent bookings</h2>
        {d.bookings.length === 0 ? <div className="muted">No bookings yet.</div> : d.bookings.map((b) => (
          <div key={b.booking_no} className="note">
            <b>{b.product_name}</b> at {b.shop_name} · {rupees(b.price_paise)} (points {rupees(b.discount_paise)}) ·{" "}
            <span className="status-pill">{b.status}</span> · {dt(b.created_at)}
          </div>
        ))}
      </div>
    </main>
  );
}

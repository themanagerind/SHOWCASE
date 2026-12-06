"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import AdminNav from "@/components/AdminNav";
import { api, rupees } from "@/lib/api";
import { type AdminCustomer, adminError, dt, useAdminGate } from "@/lib/admin";

type Detail = {
  customer: AdminCustomer;
  contact_consent: boolean;
  language: string;
  last_login_at: string | null;
  shops: { slug: string; shop_name: string; source: string; is_favourite: boolean; joined_at: string }[];
  bookings: { booking_no: string; product_name: string; status: string; price_paise: number; discount_paise: number; created_at: string; shop_name: string }[];
  market: { active: number; sold: number };
};

/** Admin: one customer, view only (owner request 2026-12-06). */
export default function AdminUser() {
  const ok = useAdminGate();
  const { id } = useParams<{ id: string }>();
  const [d, setD] = useState<Detail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { if (ok) api<Detail>(`/admin/customers/${id}`).then(setD, (e) => setErr(adminError(e))); }, [ok, id]);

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
          {c.has_shop_account && " · also has a shop account"}
        </div>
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

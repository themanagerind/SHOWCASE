"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import AdminNav from "@/components/AdminNav";
import { api, rupees } from "@/lib/api";
import { type AdminCustomer, dt, useAdminGate, useIsSuperAdmin } from "@/lib/admin";

const PAGE = 50;

/** Admin: customers (view only). SUPER_ADMIN sees full numbers (each view is in the audit log); SUPPORT masked. */
export default function AdminUsers() {
  const ok = useAdminGate();
  const isSuper = useIsSuperAdmin(ok);
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<{ total: number; items: AdminCustomer[] } | null>(null);

  useEffect(() => {
    if (!ok) return;
    const id = setTimeout(() => {
      const qs = new URLSearchParams({ limit: String(PAGE), offset: String(offset) });
      if (q.trim()) qs.set("q", q.trim());
      api<{ total: number; items: AdminCustomer[] }>(`/admin/customers?${qs}`).then(setData);
    }, 300);
    return () => clearTimeout(id);
  }, [ok, q, offset]);

  if (!ok) return <main><div className="card">Loading…</div></main>;
  return (
    <main className="stack wide">
      <AdminNav />
      <h1>Users {data && <span className="muted">({data.total})</span>}</h1>
      <input type="search" aria-label="Search users" value={q} maxLength={60}
        placeholder={isSuper ? "Name, city, pincode or mobile number" : "Name, city or pincode"}
        onChange={(e) => { setQ(e.target.value); setOffset(0); }} />
      <div className="note">
        {isSuper ? "Full numbers are shown to SUPER_ADMIN; every view is saved in the audit log." : "Numbers are partly hidden for SUPPORT."}
      </div>
      {!data ? <div className="card">Loading…</div> : data.items.length === 0 ? (
        <div className="card muted">No users found.</div>
      ) : data.items.map((c) => (
        <Link key={c.id} href={`/admin/users/${c.id}`} className="card prow" style={{ color: "inherit", textDecoration: "none" }}>
          <div className="info">
            <b>{c.name || "(no name yet)"}</b>
            <div className="note">{c.phone} · <span className="cap">{c.city || "—"}</span> {c.pincode || ""} · joined {dt(c.joined_at)}</div>
            <div className="note">
              {c.shops_joined} shop{c.shops_joined === 1 ? "" : "s"} · {c.bookings} booking{c.bookings === 1 ? "" : "s"} · {rupees(c.wallet_paise)} points
              {c.signup_source === "THE_MANAGER" && <span className="status-pill">THE-MANAGER</span>}
              {c.has_shop_account && <span className="status-pill">also a shop owner</span>}
            </div>
          </div>
          <span aria-hidden="true">›</span>
        </Link>
      ))}
      {data && data.total > PAGE && (
        <div className="row">
          <button className="btn secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>← Previous</button>
          <div className="muted" style={{ alignSelf: "center" }}>{offset + 1}–{Math.min(offset + PAGE, data.total)} of {data.total}</div>
          <button className="btn secondary" disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>Next →</button>
        </div>
      )}
    </main>
  );
}

"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import AdminNav from "@/components/AdminNav";
import { api } from "@/lib/api";
import { type AdminPartnerType, type AdminRow, dt, useAdminGate } from "@/lib/admin";

const STATUSES = ["", "TRIAL", "ACTIVE", "GRACE", "EXPIRED", "CANCELLED"];

export default function AdminRetailersPage() {
  return <Suspense><AdminRetailers /></Suspense>;
}

function AdminRetailers() {
  const ok = useAdminGate();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState(useSearchParams().get("deletion_requested") ? "DELETE" : "");
  const [data, setData] = useState<{ total: number; items: AdminRow[] } | null>(null);
  const [ptype, setPtype] = useState(""); // "" all, "none" not chosen, or a type id
  const [types, setTypes] = useState<AdminPartnerType[]>([]);
  useEffect(() => { if (ok) api<AdminPartnerType[]>("/admin/partner-types").then(setTypes, () => {}); }, [ok]);

  useEffect(() => {
    if (!ok) return;
    const id = setTimeout(() => {
      const qs = new URLSearchParams({ limit: "100" });
      if (q.trim()) qs.set("q", q.trim());
      if (status === "NONE") qs.set("no_plan", "true");
      else if (status === "DELETE") qs.set("deletion_requested", "true");
      else if (status) qs.set("status", status);
      if (ptype) qs.set("partner_type", ptype);
      api<{ total: number; items: AdminRow[] }>(`/admin/retailers?${qs}`).then(setData);
    }, 250);
    return () => clearTimeout(id);
  }, [ok, q, status, ptype]);

  if (!ok) return <main><div className="card">Loading…</div></main>;
  return (
    <main className="stack wide">
      <AdminNav />
      <h1>Partners {data && <span className="muted">({data.total})</span>}</h1>
      <div className="row">
        <input type="text" aria-label="Search shop, phone, city" placeholder="Search shop, phone, city" value={q} onChange={(e) => setQ(e.target.value)} />
        <select aria-label="Subscription status" value={status} onChange={(e) => setStatus(e.target.value)} style={{ flex: "0 0 140px" }}>
          {STATUSES.map((s) => <option key={s} value={s}>{s || "All statuses"}</option>)}
          <option value="NONE">No plan</option>
          <option value="DELETE">Asked to delete</option>
        </select>
        <select aria-label="Partner type" value={ptype} onChange={(e) => setPtype(e.target.value)} style={{ flex: "0 0 140px" }}>
          <option value="">All types</option>
          {types.map((x) => <option key={x.id} value={x.id}>{x.name}{x.is_active ? "" : " (hidden)"}</option>)}
          <option value="none">Type not chosen</option>
        </select>
      </div>
      {data?.items.map((r) => (
        <Link key={r.id} href={`/admin/retailers/${r.id}`} className="card prow plink">
          <div className="info">
            <div className="pname">{r.shop_name}</div>
            <div className="muted">{r.phone} · <span className="cap">{r.city}</span> · /{r.slug}</div>
            <div className="note">Type: {r.partner_type_name ?? <i>not chosen</i>}</div>
            {r.deletion_requested_at && <div className="status-pill bad">Asked to delete · {dt(r.deletion_requested_at)}</div>}
          </div>
          <div style={{ textAlign: "right" }}>
            <div><span className="plan-pill">{r.plan_code ?? "—"}</span></div>
            <div className={`status-pill ${r.status === "EXPIRED" || !r.status ? "bad" : ""}`}>{r.status ?? "NO PLAN"}</div>
            <div className="note">{r.status === "GRACE" ? `grace → ${dt(r.grace_ends_at)}` : dt(r.current_period_end)}</div>
          </div>
        </Link>
      ))}
    </main>
  );
}

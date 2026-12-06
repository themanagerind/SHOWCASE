"use client";

import { useCallback, useEffect, useState } from "react";
import AdminNav from "@/components/AdminNav";
import { api } from "@/lib/api";
import { adminError, dt, useAdminGate, useIsSuperAdmin, VIEW_ONLY_NOTE } from "@/lib/admin";

type Row = {
  id: string; slug: string; shop_name: string; category: string; address_line: string; city: string; pincode: string;
  phone: string; whatsapp_number: string | null; created_at: string; products: number;
  approval_status: "PENDING" | "APPROVED" | "REJECTED"; rejection_reason: string | null;
};

/** Admin: a ready shop goes online only when a SUPER_ADMIN switches on Go live (owner decisions 2026-12-06). */
export default function AdminApprovals() {
  const ok = useAdminGate();
  const isSuper = useIsSuperAdmin(ok);
  const [tab, setTab] = useState<"PENDING" | "REJECTED">("PENDING");
  const [items, setItems] = useState<Row[] | null>(null);
  const [rejecting, setRejecting] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const load = useCallback(() => api<Row[]>(`/admin/shop-approvals?status=${tab}`).then(setItems), [tab]);
  useEffect(() => { if (ok) load(); }, [ok, load]);

  async function act(r: Row, action: "approve" | "reject") {
    if (busy) return;
    setBusy(true);
    setMsg(null);
    try {
      await api(`/admin/retailers/${r.id}/${action === "approve" ? "go-live" : "reject"}`, {
        method: "POST", body: JSON.stringify(action === "reject" ? { reason: reason.trim() } : { live: true }),
      });
      setMsg({ ok: true, text: action === "approve" ? `${r.shop_name} is live now.` : `${r.shop_name} rejected.` });
      setRejecting(null);
      setReason("");
    } catch (e) { setMsg({ ok: false, text: adminError(e) }); }
    setBusy(false);
    await load();
  }

  if (!ok || !items) return <main><div className="card">Loading…</div></main>;
  return (
    <main className="stack wide">
      <AdminNav />
      <h1>Go live</h1>
      <div className="note">Shops whose retailer has filled in the details. A shop is online only after you switch on Go live; its free trial starts then. You can switch it off any time on the shop&apos;s page.</div>
      <div className="chips">
        {(["PENDING", "REJECTED"] as const).map((s) => (
          <button key={s} className={`chip ${tab === s ? "on" : ""}`} aria-pressed={tab === s} onClick={() => setTab(s)}>
            {s === "PENDING" ? "Waiting for Go live" : "Rejected"}
          </button>
        ))}
      </div>
      {!isSuper && <div className="note">{VIEW_ONLY_NOTE}</div>}
      {msg && <div className={msg.ok ? "success" : "banner warn"} role="status">{msg.text}</div>}
      {items.length === 0 && <div className="card muted">{tab === "PENDING" ? "No shops waiting for Go live." : "No rejected shops."}</div>}
      {items.map((r) => (
        <div className="card stack" key={r.id}>
          <div>
            <b>{r.shop_name}</b> <span className="muted">· {r.category}</span>
            <div className="note">/{r.slug} · signed up {dt(r.created_at)}</div>
          </div>
          <div>{r.address_line}, <span className="cap">{r.city}</span> {r.pincode}</div>
          <div className="note">Phone {r.phone}{r.whatsapp_number ? ` · WhatsApp ${r.whatsapp_number}` : ""} · {r.products} product(s) ready</div>
          {r.rejection_reason && <div className="banner warn">Reason given: {r.rejection_reason}</div>}
          {isSuper && tab === "PENDING" && (
            rejecting === r.id ? (
              <div className="stack">
                <label htmlFor={`reason-${r.id}`}>Reason (the shop owner sees this)</label>
                <textarea id={`reason-${r.id}`} value={reason} maxLength={300} rows={2} onChange={(e) => setReason(e.target.value)} />
                <div className="row">
                  <button className="btn" style={{ background: "var(--danger)" }} disabled={busy || reason.trim().length < 3} onClick={() => act(r, "reject")}>Reject</button>
                  <button className="btn secondary" disabled={busy} onClick={() => { setRejecting(null); setReason(""); }}>Cancel</button>
                </div>
              </div>
            ) : (
              <div className="row">
                <button className="btn" disabled={busy} onClick={() => confirm(`Go live: ${r.shop_name}? It goes online now and its free trial starts.`) && act(r, "approve")}>Go live ON</button>
                <button className="btn secondary" disabled={busy} onClick={() => setRejecting(r.id)}>Reject…</button>
              </div>
            )
          )}
        </div>
      ))}
    </main>
  );
}

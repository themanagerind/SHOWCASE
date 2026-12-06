"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import AdminNav from "@/components/AdminNav";
import { api, rupees } from "@/lib/api";
import { dt, useAdminGate } from "@/lib/admin";

type Overview = {
  generated_at: string;
  approvals: { pending: number; oldest_waiting_since: string | null; deletion_requests: number };
  users: { total: number; today: number; last_7_days: number; last_30_days: number; from_the_manager: number };
  shops: {
    total: number; approved: number; pending: number; rejected: number; on_trial: number; expired: number;
    new_last_30_days: number; live_by_plan: Record<string, number>;
  };
  revenue: {
    this_month_paise: number; last_month_paise: number; total_paise: number; online_total_paise: number;
    manual_total_paise: number; payments_this_month: number;
  };
  marketplace: { active_items: number; sold_total: number; sold_last_30_days: number; listed_last_30_days: number; active_sellers: number };
};

const Stat = ({ n, label, href }: { n: string | number; label: string; href?: string }) => {
  const body = <><div className="num">{n}</div><div className="lbl">{label}</div></>;
  return href ? <Link className="stat stat-link" href={href}>{body}</Link> : <div className="stat">{body}</div>;
};

/** Admin home: approval requests, users and shops, plan income, marketplace (owner request 2026-12-06). */
export default function AdminOverview() {
  const ok = useAdminGate();
  const [o, setO] = useState<Overview | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => { if (ok) api<Overview>("/admin/overview").then(setO, () => setFailed(true)); }, [ok]);

  if (!ok || !o) return <main className="wide"><div className="card">{failed ? "Could not load. Try again." : "Loading…"}</div></main>;
  const { approvals: a, users: u, shops: s, revenue: r, marketplace: m } = o;
  return (
    <main className="stack wide">
      <AdminNav />
      <h1>Overview</h1>
      <div className="note">Updated {dt(o.generated_at)} · days and months in Indian time</div>

      <section className="card stack">
        <h2>Go live requests</h2>
        {a.pending > 0 ? (
          <div className="banner warn">
            <b>{a.pending}</b> shop{a.pending === 1 ? "" : "s"} waiting for Go live
            {a.oldest_waiting_since && <> · oldest since {dt(a.oldest_waiting_since)}</>}
          </div>
        ) : <div className="banner ok">No shop is waiting.</div>}
        <Link className="btn" href="/admin/approvals">Open Go live list</Link>
        {a.deletion_requests > 0 && (
          <Link className="banner warn" href="/admin/retailers?deletion_requested=true">
            <b>{a.deletion_requests}</b> shop{a.deletion_requests === 1 ? "" : "s"} asked to delete the account
          </Link>
        )}
      </section>

      <section className="card stack">
        <h2>Users</h2>
        <div className="stats">
          <Stat n={u.total} label="Customers in total" href="/admin/users" />
          <Stat n={u.today} label="New today" />
          <Stat n={u.last_7_days} label="New in 7 days" />
          <Stat n={u.last_30_days} label="New in 30 days" />
          <Stat n={u.from_the_manager} label="Came from THE-MANAGER" />
        </div>
      </section>

      <section className="card stack">
        <h2>Shops</h2>
        <div className="stats">
          <Stat n={s.approved} label="Live (Go live ON)" href="/admin/retailers" />
          <Stat n={s.pending} label="Waiting for Go live" href="/admin/approvals" />
          <Stat n={s.rejected} label="Rejected" />
          <Stat n={s.new_last_30_days} label="New in 30 days" />
          <Stat n={s.live_by_plan.BASIC ?? 0} label="Live on BASIC" />
          <Stat n={s.live_by_plan.PRO ?? 0} label="Live on PRO" />
          <Stat n={s.live_by_plan.PREMIUM ?? 0} label="Live on PREMIUM" />
          <Stat n={s.on_trial} label="On free trial" />
          <Stat n={s.expired} label="Plan expired" />
        </div>
      </section>

      <section className="card stack">
        <h2>Income from plans</h2>
        <div className="stats">
          <Stat n={rupees(r.this_month_paise)} label={`This month (${r.payments_this_month} payment${r.payments_this_month === 1 ? "" : "s"})`} />
          <Stat n={rupees(r.last_month_paise)} label="Last month" />
          <Stat n={rupees(r.total_paise)} label="Total" />
          <Stat n={rupees(r.online_total_paise)} label="Total online (Razorpay)" />
          <Stat n={rupees(r.manual_total_paise)} label="Total recorded by admin" />
        </div>
        <div className="note">Amounts include GST.</div>
      </section>

      <section className="card stack">
        <h2>Community Marketplace</h2>
        <div className="stats">
          <Stat n={m.active_items} label="Items on sale now" />
          <Stat n={m.active_sellers} label="People selling now" />
          <Stat n={m.listed_last_30_days} label="Listed in 30 days" />
          <Stat n={m.sold_last_30_days} label="Sold in 30 days" />
          <Stat n={m.sold_total} label="Sold in total" />
        </div>
      </section>
    </main>
  );
}

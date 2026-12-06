"use client";

import Link from "next/link";
import BrandWatermark from "@/components/BrandWatermark";
import { usePathname } from "next/navigation";

const TABS = [
  { href: "/admin", label: "Overview" },
  { href: "/admin/approvals", label: "Shop approvals" },
  { href: "/admin/retailers", label: "Retailers" },
  { href: "/admin/users", label: "Users" },
  { href: "/admin/plans", label: "Plans & prices" },
  { href: "/admin/rewards", label: "Rewards" },
  { href: "/admin/reviews", label: "Reviews" },
  { href: "/admin/settings", label: "Settings" },
  { href: "/admin/audit", label: "Audit log" },
];

export default function AdminNav() {
  const path = usePathname();
  return (
    <>
    <BrandWatermark />
    <nav className="rnav">
      {TABS.map((t) => {
        const on = t.href === "/admin" ? path === "/admin" : path.startsWith(t.href);
        return <Link key={t.href} href={t.href} className={on ? "on" : ""}>{t.label}</Link>;
      })}
    </nav>
    </>
  );
}

"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

/** The separate shop-owner login is gone (owner decision 2026-12-06): one login for everyone. Old links land here. */
export default function RetailerLoginPage() {
  const router = useRouter();
  useEffect(() => router.replace("/login?next=/retailer"), [router]);
  return null;
}

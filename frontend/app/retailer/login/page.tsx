"use client";

import { Suspense } from "react";
import LoginForm from "@/components/LoginForm";

/** Shop owners log in here: a separate account from their customer account, even with the same number. */
export default function RetailerLoginPage() {
  return <Suspense><LoginForm account="RETAILER" /></Suspense>;
}

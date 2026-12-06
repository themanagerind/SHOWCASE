"use client";

import { Suspense } from "react";
import LoginForm from "@/components/LoginForm";

/** Everyone signs up as a normal user, shop owners too (owner decision 2026-12-06). */
export default function SignupPage() {
  return <Suspense><LoginForm signup /></Suspense>;
}

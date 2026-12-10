"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

/** Old link (Profile -> Account & privacy). Download / delete now live in the privacy policy under "Your rights"
 * (owner request 2026-12-10). */
export default function OldAccountPrivacy() {
  const router = useRouter();
  useEffect(() => router.replace("/privacy#rights"), [router]);
  return null;
}

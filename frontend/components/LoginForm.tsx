"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ApiError, type Profile, saveTokens } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { type Lang, messages } from "@/lib/messages";
import { readPrefill } from "@/lib/prefill";
import { errorKey } from "@/lib/errors";
import { safeNext } from "@/lib/safe-next";

/**
 * OTP login for one of the two separate accounts (owner decision 2026-12-06): CUSTOMER (shopping, wallet,
 * bookings, marketplace) or RETAILER (the shop). The same phone may have both; their data never mix.
 */
export default function LoginForm({ account }: { account: "CUSTOMER" | "RETAILER" }) {
  const shopOwner = account === "RETAILER";
  const { t, setLang } = useI18n();
  const router = useRouter();
  const params = useSearchParams();
  const next = safeNext(params.get("next"), shopOwner ? "/retailer" : "/favourites");
  const loggedOut = params.get("reason") === "logged_out";
  const [phone, setPhone] = useState("");
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fromTM, setFromTM] = useState(false);
  // Arriving from THE-MANAGER "Shop Now": the number is filled in (still editable); OTP is always required.
  useEffect(() => {
    const p = !shopOwner && next.startsWith("/welcome") ? readPrefill() : null;
    if (p) { setPhone(p.mobile.replace(/^\+91/, "")); setFromTM(true); }
  }, [next, shopOwner]);

  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(t(errorKey(e)));
    } finally {
      setBusy(false);
    }
  }

  const sendOtp = () =>
    run(async () => {
      const r = await api<{ phone: string }>("/auth/otp/request", { method: "POST", body: JSON.stringify({ phone }) });
      setSentTo(r.phone);
    });

  const verify = () =>
    run(async () => {
      const r = await api<{ access_token: string; refresh_token: string }>("/auth/otp/verify", {
        method: "POST",
        body: JSON.stringify({ phone: sentTo, code, account_type: account }),
      });
      saveTokens(r.access_token, r.refresh_token);
      if (shopOwner) {
        // No shop yet → shop setup; otherwise where the owner was going (the dashboard by default).
        const hasShop = await api("/retailers/me").then(() => true, (e) => !(e instanceof ApiError && e.code === "no_shop"));
        router.replace(hasShop ? (next.startsWith("/retailer") ? next : "/retailer") : "/retailer/setup");
        return;
      }
      // Use the language saved in the profile on this device too (deep audit B7).
      const p = await api<Profile>("/customers/me").catch(() => null);
      if (p?.profile_complete && p.preferred_language in messages) setLang(p.preferred_language as Lang);
      // Admins land on the admin overview unless a page asked for somewhere else (owner request 2026-12-06).
      const isAdmin = !params.get("next") && (await api<{ roles: string[] }>("/auth/me").then((m) => m.roles.includes("admin"), () => false));
      router.replace(isAdmin ? "/admin" : next.startsWith("/retailer") ? "/" : next);
    });

  return (
    <main>
      <div className="card stack">
        <h1>{shopOwner ? t("rl_title") : t("login")}</h1>
        {shopOwner && <div className="note">{t("rl_intro")}</div>}
        {loggedOut && <div className="banner warn">{t("s_loggedOut")}</div>}
        {fromTM && !sentTo && <div className="banner info">{t("pf_loginHint")}</div>}
        {!sentTo ? (
          <form className="stack" onSubmit={(e) => { e.preventDefault(); sendOtp(); }}>
            <div>
              <label htmlFor="phone">{t("phoneLabel")}</label>
              <input id="phone" type="tel" inputMode="numeric" autoComplete="tel" placeholder={t("phonePlaceholder")}
                value={phone} onChange={(e) => setPhone(e.target.value)} required />
            </div>
            <button className="btn" disabled={busy || phone.replace(/\D/g, "").length < 10}>{t("sendOtp")}</button>
          </form>
        ) : (
          <form className="stack" onSubmit={(e) => { e.preventDefault(); verify(); }}>
            <div>
              <label htmlFor="otp">{t("otpLabel")} {sentTo}</label>
              <input id="otp" type="text" inputMode="numeric" autoComplete="one-time-code" maxLength={6}
                value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} required />
            </div>
            <button className="btn" disabled={busy || code.length < 4}>{t("verify")}</button>
            <button type="button" className="btn secondary" onClick={() => { setSentTo(null); setCode(""); }}>
              {t("changeNumber")}
            </button>
          </form>
        )}
        {error && <div className="error">{error}</div>}
        <Link className="note" href={shopOwner ? "/login" : "/retailer/login"}>
          {shopOwner ? t("rl_customerLink") : t("rl_link")} →
        </Link>
      </div>
    </main>
  );
}

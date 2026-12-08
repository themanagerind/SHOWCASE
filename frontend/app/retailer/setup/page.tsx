"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ApiError, isLoggedIn, loginPath } from "@/lib/api";
import { errorKey } from "@/lib/errors";
import { PageLoading } from "@/components/LoadError";
import { useI18n } from "@/lib/i18n";
import type { MyShop } from "@/lib/retailer";
import PartnerTypeSelect from "@/components/PartnerTypeSelect";

const slugify = (s: string) =>
  s.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60);

export default function ShopSetupPage() {
  const { t } = useI18n();
  const router = useRouter();
  const [f, setF] = useState({
    shop_name: "", slug: "", category: "", address_line: "", city: "", state: "", pincode: "",
    phone: "", whatsapp_number: "", upi_id: "", payment_link: "",
  });
  const [partnerType, setPartnerType] = useState("");
  const [slugTouched, setSlugTouched] = useState(false);
  const [loc, setLoc] = useState<{ lat: number; lng: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  // A shop waiting for approval (or rejected) edits its details here; an approved shop goes to the dashboard.
  const [existing, setExisting] = useState<MyShop | null>(null);
  const [ready, setReady] = useState(false); // the form shows once we know whether a shop exists

  useEffect(() => {
    if (!isLoggedIn()) {
      router.replace(loginPath("/retailer/setup"));
      return;
    }
    api<MyShop & Record<string, unknown>>("/retailers/me").then((s) => {
      if (s.approval_status === "APPROVED") { router.replace("/retailer"); return; }
      const str = (k: string) => (typeof s[k] === "string" ? (s[k] as string) : "");
      setExisting(s);
      setPartnerType(s.partner_type_id ?? "");
      setSlugTouched(true);
      setF({
        shop_name: s.shop_name, slug: s.slug, category: s.category, address_line: str("address_line"), city: s.city,
        state: str("state"), pincode: str("pincode"), phone: str("phone").replace(/^\+91/, ""),
        whatsapp_number: str("whatsapp_number").replace(/^\+91/, ""), upi_id: str("upi_id"), payment_link: str("payment_link"),
      });
      if (typeof s.lat === "number" && typeof s.lng === "number") setLoc({ lat: s.lat, lng: s.lng });
      setReady(true);
    }).catch((e) => {
      if (e instanceof ApiError && e.code === "retailer_account_only") router.replace(loginPath("/retailer/setup"));
      else setReady(true); // no shop yet: a new one is set up here
    });
  }, [router]);

  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => {
    const v = e.target.value;
    setF((prev) => ({
      ...prev,
      [k]: v,
      ...(k === "shop_name" && !slugTouched ? { slug: slugify(v) } : {}),
    }));
  };

  function useMyLocation() {
    navigator.geolocation?.getCurrentPosition(
      (p) => setLoc({ lat: p.coords.latitude, lng: p.coords.longitude }),
      () => setErr(t("r_locationNeeded")),
      { enableHighAccuracy: true, timeout: 10000 },
    );
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!loc) {
      setErr(t("r_locationNeeded"));
      return;
    }
    setBusy(true);
    setErr(null);
    const body: Record<string, unknown> = { ...f, partner_type_id: partnerType, lat: loc.lat, lng: loc.lng };
    for (const k of ["state", "phone", "whatsapp_number", "upi_id", "payment_link"]) if (!body[k]) delete body[k];
    try {
      if (existing) {
        await api("/retailers/me", { method: "PATCH", body: JSON.stringify(body) });
        if (existing.approval_status === "REJECTED") await api("/retailers/me/resubmit", { method: "POST" });
      } else {
        await api("/retailers", { method: "POST", body: JSON.stringify(body) });
      }
      router.replace("/retailer");
    } catch (e2) {
      setErr(t(errorKey(e2)));
    } finally {
      setBusy(false);
    }
  }

  const field = (k: keyof typeof f, label: string, props: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <div>
      <label htmlFor={k}>{label}</label>
      <input id={k} type="text" value={f[k]} onChange={set(k)} {...props} />
    </div>
  );

  if (!ready) return <PageLoading failed={false} />;
  return (
    <main>
      <form className="card stack" onSubmit={submit}>
        <h1>{existing ? t("ap_editTitle") : t("r_setupTitle")}</h1>
        {!existing && <div className="banner info">{t("ap_setupNote")}</div>}
        {field("shop_name", t("r_shopName"), { required: true, minLength: 2 })}
        <div>
          <label htmlFor="slug">{t("r_link")}</label>
          <input id="slug" type="text" value={f.slug} required minLength={3} pattern="[a-z0-9][a-z0-9\-]{1,58}[a-z0-9]"
            onChange={(e) => { setSlugTouched(true); setF({ ...f, slug: e.target.value.toLowerCase() }); }} />
          <div className="note">{t("r_linkHelp")}{f.slug || "…"}</div>
        </div>
        <PartnerTypeSelect value={partnerType} onChange={setPartnerType} current={existing} />
        {field("category", t("r_category"), { required: true, placeholder: "Electronics" })}
        {field("address_line", t("r_address"), { required: true, autoComplete: "street-address" })}
        <div className="row">
          {field("pincode", t("pincode"), { required: true, inputMode: "numeric", maxLength: 6, pattern: "[1-9][0-9]{5}" })}
          {field("city", t("city"), { required: true })}
        </div>
        {field("state", t("r_state"))}
        <div className="row">
          {field("phone", t("r_phone"), { inputMode: "tel" })}
          {field("whatsapp_number", t("r_whatsapp"), { inputMode: "tel" })}
        </div>
        {field("upi_id", t("r_upi"), { placeholder: "name@okicici" })}
        {field("payment_link", t("r_paymentLink"), { type: "url", placeholder: "https://" })}
        <div>
          <label>{t("r_location")}</label>
          {loc ? (
            <div className="banner ok">📍 {t("r_locationSet")} ({loc.lat.toFixed(4)}, {loc.lng.toFixed(4)})</div>
          ) : (
            <button type="button" className="btn secondary" onClick={useMyLocation}>📍 {t("r_useLocation")}</button>
          )}
        </div>
        {err && <div className="error">{err}</div>}
        <button className="btn" disabled={busy}>
          {!existing ? t("r_create") : existing.approval_status === "REJECTED" ? t("ap_saveResubmit") : t("r_save")}
        </button>
      </form>
    </main>
  );
}

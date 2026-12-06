import type { Metadata } from "next";
import { notFound } from "next/navigation";
import ShopView from "./ShopView";
import type { Storefront } from "@/lib/api";

const SERVER_API = process.env.API_INTERNAL_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8001/api/v1";

/** null = API unreachable (page shows "not available"); "missing" = the API says there is no live shop → HTTP 404. */
async function load(slug: string): Promise<Storefront | null | "missing"> {
  try {
    const r = await fetch(`${SERVER_API}/retailers/${encodeURIComponent(slug)}`, { next: { revalidate: 60 } });
    if (r.status === 404) return "missing";
    return r.ok ? r.json() : null;
  } catch {
    return null;
  }
}

const title = (s: string) => s.replace(/\b\p{L}/gu, (c) => c.toUpperCase());

type Props = { params: Promise<{ slug: string }>; searchParams: Promise<{ src?: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const data = await load((await params).slug);
  if (!data || data === "missing") return {};
  const { shop } = data;
  // Search engines and link previews need a description even when the shop has not written one (QA: SEO 82).
  const fallback = `${shop.shop_name}: ${title(shop.category)} shop in ${title(shop.city)}. See products, prices and timings on SHOWCASE.`;
  return { title: `${shop.shop_name} · SHOWCASE`, description: (shop.description?.trim() || fallback).slice(0, 160) };
}

export default async function ShopPage({ params, searchParams }: Props) {
  const { slug } = await params;
  const { src } = await searchParams;
  const data = await load(slug);
  if (data === "missing") notFound(); // a real 404, not a 200 "not found" page (QA)
  return <ShopView data={data} slug={slug} source={src === "qr" ? "QR" : "LINK"} />;
}

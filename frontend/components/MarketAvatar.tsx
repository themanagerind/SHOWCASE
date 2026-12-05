import { mediaUrl } from "@/lib/market";

export default function MarketAvatar({ name, url, size = 56 }: { name: string; url: string | null; size?: number }) {
  const src = mediaUrl(url);
  return src
    ? <img className="mk-avatar" src={src} alt="" style={{ width: size, height: size }} />
    : <div className="mk-avatar" style={{ width: size, height: size }} aria-hidden>{name.slice(0, 1).toUpperCase()}</div>;
}

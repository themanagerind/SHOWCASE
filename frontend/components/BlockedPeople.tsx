"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import Avatar from "@/components/MarketAvatar";
import { errorKey } from "@/lib/errors";
import { useI18n } from "@/lib/i18n";
import { type Blocked, blocks, unblock } from "@/lib/marketChat";

/** Profile → Blocked people (SPEC 4.13, step 9b): marketplace blocks, with Unblock. */
export default function BlockedPeople() {
  const { t } = useI18n();
  const [list, setList] = useState<Blocked[] | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => { blocks().then(setList).catch(() => setList([])); }, []);

  async function undo(id: string) {
    setMsg(null);
    try {
      await unblock(id);
      setList((l) => (l ?? []).filter((b) => b.person.id !== id));
    } catch (e) {
      setMsg(t(errorKey(e)));
    }
  }

  if (list === null) return null;
  return (
    <section className="card stack" aria-labelledby="blocked-title">
      <h2 id="blocked-title">🚫 {t("ch_blockedPeople")}</h2>
      {list.length === 0 ? (
        <p className="muted" style={{ margin: 0 }}>{t("ch_noBlocked")}</p>
      ) : (
        <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {list.map((b) => (
            <li key={b.person.id} className="fav">
              <Avatar name={b.person.name} url={b.person.photo_url} size={40} />
              <div className="info"><Link href={`/market/u/${b.person.id}`}>{b.person.name}</Link></div>
              <button className="btn secondary" style={{ width: "auto" }} onClick={() => undo(b.person.id)}>{t("ch_unblock")}</button>
            </li>
          ))}
        </ul>
      )}
      {msg && <div className="error" role="alert">{msg}</div>}
    </section>
  );
}

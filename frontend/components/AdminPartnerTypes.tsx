"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { adminError, type AdminPartnerType } from "@/lib/admin";

/** Admin → Settings: Partner types (SPEC 3). Only a SUPER_ADMIN adds, renames or hides; there is no delete, so a
 * Partner's type never breaks. Product / Services / Manufacturer show in each language until renamed. */
export default function AdminPartnerTypes({ isSuper }: { isSuper: boolean }) {
  const [types, setTypes] = useState<AdminPartnerType[] | null>(null);
  const [name, setName] = useState("");
  const [edit, setEdit] = useState<{ id: string; name: string } | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const load = useCallback(() => api<AdminPartnerType[]>("/admin/partner-types").then(setTypes), []);
  useEffect(() => { load(); }, [load]);

  async function run(text: string, fn: () => Promise<unknown>) {
    setMsg(null);
    try { await fn(); setMsg({ ok: true, text }); await load(); } catch (e) { setMsg({ ok: false, text: adminError(e) }); }
  }
  const patch = (id: string, body: object) =>
    api(`/admin/partner-types/${id}`, { method: "PATCH", body: JSON.stringify(body) });

  return (
    <div className="card stack">
      <h2>Partner types</h2>
      <div className="note">Every Partner picks one type in their shop form. Customers do not see it. Hidden types are
        not offered to new choices; Partners who already have one keep it. Types cannot be deleted. Built-in types show
        in each language until renamed.</div>
      {msg && <div className={msg.ok ? "success" : "banner warn"}>{msg.text}</div>}
      {types?.map((x) => (
        <div key={x.id} className="row" style={{ alignItems: "center", opacity: x.is_active ? 1 : 0.6 }}>
          {edit?.id === x.id ? (
            <>
              <input type="text" aria-label="New name" value={edit.name} maxLength={40} onChange={(e) => setEdit({ ...edit, name: e.target.value })} />
              <button className="btn" disabled={edit.name.trim().length < 2}
                onClick={() => run("Name saved", async () => { await patch(x.id, { name: edit.name }); setEdit(null); })}>Save</button>
              <button className="btn secondary" onClick={() => setEdit(null)}>Cancel</button>
            </>
          ) : (
            <>
              <div style={{ flex: 1 }}>
                <b>{x.name}</b>
                <div className="note">{x.code ? "Built-in · " : ""}{x.partners} Partner{x.partners === 1 ? "" : "s"}{x.is_active ? "" : " · hidden"}</div>
              </div>
              {isSuper && <button type="button" className="small-btn" onClick={() => setEdit({ id: x.id, name: x.name })}>Rename</button>}
              {isSuper && (
                <button type="button" className="small-btn" onClick={() => run(x.is_active ? "Hidden" : "Shown again",
                  () => patch(x.id, { is_active: !x.is_active }))}>{x.is_active ? "Hide" : "Show"}</button>
              )}
            </>
          )}
        </div>
      ))}
      {isSuper && (
        <form className="row" onSubmit={(e) => { e.preventDefault(); run(`Added "${name.trim()}"`, async () => {
          await api("/admin/partner-types", { method: "POST", body: JSON.stringify({ name }) }); setName(""); }); }}>
          <input type="text" aria-label="New type name" placeholder="New type, e.g. Wholesaler" value={name} maxLength={40}
            onChange={(e) => setName(e.target.value)} />
          <button className="btn" disabled={name.trim().length < 2}>Add type</button>
        </form>
      )}
      {edit && types?.find((x) => x.id === edit.id)?.code && (
        <div className="note">Renaming a built-in type shows the new name in every language (no translation).</div>
      )}
    </div>
  );
}

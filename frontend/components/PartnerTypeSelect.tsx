"use client";

import { useI18n } from "@/lib/i18n";
import { partnerTypeLabel, usePartnerTypes } from "@/lib/partnerTypes";

/** One required choice: what kind of Partner this shop is (SPEC 3). A type SHOWCASE has since hidden stays
 * selectable for the shop that already has it. */
export default function PartnerTypeSelect({ value, onChange, current }: {
  value: string;
  onChange: (id: string) => void;
  current?: { partner_type_id?: string | null; partner_type_code?: string | null; partner_type_name?: string | null } | null;
}) {
  const { t } = useI18n();
  const types = usePartnerTypes();
  const keepHidden = current?.partner_type_id && types && !types.some((x) => x.id === current.partner_type_id)
    ? { id: current.partner_type_id, code: current.partner_type_code ?? null, name: current.partner_type_name ?? "" }
    : null;
  return (
    <div>
      <label htmlFor="partner_type">{t("pt_label")}</label>
      <select id="partner_type" required value={value} onChange={(e) => onChange(e.target.value)} disabled={!types}>
        <option value="">{t("pt_choose")}</option>
        {keepHidden && <option value={keepHidden.id}>{partnerTypeLabel(keepHidden, t)}</option>}
        {types?.map((x) => <option key={x.id} value={x.id}>{partnerTypeLabel(x, t)}</option>)}
      </select>
    </div>
  );
}

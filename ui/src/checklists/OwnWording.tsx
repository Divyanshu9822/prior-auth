import { useState } from "react";

import { api } from "../shared/api";
import { Area } from "../shared/Field";
import { FormDialog } from "../shared/FormDialog";
import type { PolicyChange, Rule } from "../shared/types";
import { NewRuleFields } from "./NewRuleFields";

interface Props {
  checklist: string;
  change: PolicyChange;
  rules: Rule[];
  onChanged: (message: string) => Promise<void>;
  onClose: () => void;
}

export function OwnWording({ checklist, change, rules, onChanged, onClose }: Props) {
  const active = rules.filter((rule) => !rule.retired);
  const [key, setKey] = useState(active[0]?.key ?? "");
  const rule = active.find((one) => one.key === key);

  async function save(values: Record<string, string>) {
    const { title, section, applies_to } = values;
    await api("POST", `/checklists/${checklist}/own-wording`, {
      policy_version_id: change.policy_version_id,
      item_key: rule?.key ?? null,
      wording: values.wording,
      policy_quote: values.policy_quote,
      rule: rule ? null : { title, section, applies_to },
    });
    await onChanged("Saved in the draft. Send it for approval when the wording is ready.");
  }

  return (
    <FormDialog
      title="Write your own wording"
      button="Put it in the draft"
      onSave={save}
      onClose={onClose}
    >
      <div className="field">
        <label htmlFor="rule">Rule</label>
        <select id="rule" value={key} onChange={(event) => setKey(event.target.value)}>
          {active.map((one) => (
            <option key={one.key} value={one.key}>
              {one.title}
            </option>
          ))}
          <option value="">A new rule</option>
        </select>
      </div>
      {!rule && <NewRuleFields />}
      <Area
        key={key}
        name="wording"
        label="What must be shown"
        rows={3}
        maxLength={2000}
        defaultValue={rule?.wording}
        help="In your own plain words"
      />
      <Area
        name="policy_quote"
        label="Sentence in the new policy"
        rows={3}
        maxLength={2000}
        help="Copied word for word"
      />
    </FormDialog>
  );
}

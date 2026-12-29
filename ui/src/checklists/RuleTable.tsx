import { Plus } from "lucide-react";
import { useState } from "react";

import { api } from "../shared/api";
import { Area, Field } from "../shared/Field";
import type { AppliesTo, ChecklistVersion, Rule } from "../shared/types";
import { FormDialog } from "../shared/FormDialog";

const APPLIES: Record<AppliesTo, string> = {
  both: "Every treatment",
  first: "First treatment",
  repeat: "Repeat treatment",
};

interface Props {
  version: ChecklistVersion;
  canWrite: boolean;
  onChanged: (message: string) => Promise<void>;
}

export function RuleTable({ version, canWrite, onChanged }: Props) {
  const [open, setOpen] = useState<Rule | "new" | null>(null);

  async function save(values: Record<string, string>) {
    const rule = {
      section: values.section,
      title: values.title,
      wording: values.wording,
      policy_quote: values.policy_quote?.trim() || null,
      applies_to: values.applies_to,
    };
    if (open === "new") {
      await api("POST", `/checklist-versions/${version.id}/rules`, rule);
      await onChanged("Rule added.");
    } else if (open) {
      await api("PATCH", `/checklist-rules/${open.id}`, { ...rule, retired: "retired" in values });
      await onChanged("Rule saved.");
    }
  }

  return (
    <section className="stack">
      <div className="page-head">
        <h2>Rules</h2>
        {canWrite && (
          <button className="btn" onClick={() => setOpen("new")}>
            <Plus className="icon" aria-hidden />
            Add a rule
          </button>
        )}
      </div>
      {version.rules.length === 0 ? (
        <div className="table-wrap empty">
          <p className="soft">No rules yet. Add one for each thing the policy asks for.</p>
        </div>
      ) : (
        <div className="table-wrap rules" tabIndex={0} role="region" aria-label="Rules">
          <table>
            <thead>
              <tr>
                <th scope="col">What must be shown</th>
                <th scope="col">Applies to</th>
                <th scope="col">Checked against</th>
                {canWrite && <th scope="col">Change</th>}
              </tr>
            </thead>
            <tbody>
              {version.rules.map((rule) => (
                <tr key={rule.id} className={rule.retired ? "off" : ""}>
                  <td>
                    <strong>{rule.title}</strong>
                    {rule.retired && " (retired)"}
                    <div>{rule.wording}</div>
                    {rule.policy_quote && (
                      <div className="soft small">Policy: {rule.policy_quote}</div>
                    )}
                  </td>
                  <td className="when">{APPLIES[rule.applies_to]}</td>
                  <td className="when">
                    <a href={rule.source_url} target="_blank" rel="noreferrer">
                      Policy version {rule.policy_label}
                    </a>
                  </td>
                  {canWrite && (
                    <td>
                      <button
                        className="link"
                        aria-label={`Edit: ${rule.title}`}
                        onClick={() => setOpen(rule)}
                      >
                        Edit
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {open && (
        <FormDialog
          title={open === "new" ? "Add a rule" : "Edit the rule"}
          button="Save rule"
          onSave={save}
          onClose={() => setOpen(null)}
        >
          <RuleFields rule={open === "new" ? null : open} />
        </FormDialog>
      )}
    </section>
  );
}

function RuleFields({ rule }: { rule: Rule | null }) {
  return (
    <>
      <div className="pair">
        <Field name="title" label="Topic" maxLength={80} defaultValue={rule?.title} />
        <Field name="section" label="Group" maxLength={80} defaultValue={rule?.section} />
      </div>
      <p className="soft small">
        Questions to doctors use the topic, so leave the target out. Write "Headache days a month",
        not "15 or more headache days".
      </p>
      <Area
        name="wording"
        label="What must be shown"
        rows={3}
        maxLength={2000}
        defaultValue={rule?.wording}
        help="In your own plain words"
      />
      <Area
        name="policy_quote"
        label="Sentence in the policy, if you have it"
        required={false}
        rows={3}
        maxLength={2000}
        defaultValue={rule?.policy_quote ?? ""}
        help="Copied word for word"
      />
      <div className="field">
        <label htmlFor="applies_to">Applies to</label>
        <select id="applies_to" name="applies_to" defaultValue={rule?.applies_to ?? "both"}>
          {Object.entries(APPLIES).map(([id, name]) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </select>
      </div>
      {rule && (
        <label className="tick">
          <input type="checkbox" name="retired" defaultChecked={rule.retired} />
          Retire this rule. It stays visible but is no longer checked.
        </label>
      )}
    </>
  );
}

import { Field } from "../shared/Field";

export function PolicyFields() {
  return (
    <>
      <Field
        name="source_url"
        label="Link to the policy page"
        type="url"
        pattern="https://.+"
        placeholder="https://"
      />
      <div className="pair">
        <Field name="label" label="Policy version" maxLength={40} help="As the payer writes it" />
        <Field name="policy_from" label="Policy in effect from" type="date" />
      </div>
    </>
  );
}

export const policyIn = (values: Record<string, string>) => ({
  label: values.label,
  effective_from: values.policy_from,
  source_url: values.source_url,
});

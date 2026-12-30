import { Field } from "../shared/Field";
import type { AppliesTo } from "../shared/types";
import { APPLIES } from "./applies";

/** Several forms can be on one page, so each gives its fields a prefix of its own. */
export function NewRuleFields({ prefix = "" }: { prefix?: string }) {
  return (
    <>
      <div className="pair">
        <Field
          name={`${prefix}title`}
          label="Topic"
          maxLength={80}
          help='Name the topic without the number, such as "Headache days a month"'
        />
        <Field name={`${prefix}section`} label="Group" maxLength={80} />
      </div>
      <div className="field">
        <label htmlFor={`${prefix}applies_to`}>Applies to</label>
        <select id={`${prefix}applies_to`} name={`${prefix}applies_to`} defaultValue="both">
          {Object.entries(APPLIES).map(([id, name]) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </select>
      </div>
    </>
  );
}

const read = (values: FormData, name: string) => {
  const value = values.get(name);
  return typeof value === "string" ? value : "";
};

export const newRuleIn = (values: FormData, prefix: string) => ({
  title: read(values, `${prefix}title`),
  section: read(values, `${prefix}section`),
  applies_to: read(values, `${prefix}applies_to`) as AppliesTo,
});

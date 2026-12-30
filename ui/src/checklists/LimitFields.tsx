import { Field } from "../shared/Field";

export function LimitFields({ answer, approval }: { answer?: number; approval?: number }) {
  return (
    <div className="pair">
      <Field
        name="answer_days"
        label="Days the payer has to decide"
        type="number"
        min={1}
        max={365}
        defaultValue={answer}
      />
      <Field
        name="approval_days"
        label="Days an approval lasts"
        type="number"
        min={1}
        max={3650}
        defaultValue={approval}
      />
    </div>
  );
}

export const limitsIn = (values: Record<string, string>) => ({
  answer_days: Number(values.answer_days),
  approval_days: Number(values.approval_days),
});

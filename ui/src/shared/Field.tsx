import type { InputHTMLAttributes, TextareaHTMLAttributes } from "react";

interface Common {
  name: string;
  label: string;
  help?: string;
}

type InputProps = Common & Omit<InputHTMLAttributes<HTMLInputElement>, "id" | "name">;
type AreaProps = Common & Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, "id" | "name">;

const helpId = (name: string, help?: string) => (help ? `${name}-help` : undefined);

/** Fields keep their own text. The form reads them all at once when it is saved. */
export function Field({ name, label, help, ...rest }: InputProps) {
  return (
    <div className="field">
      <label htmlFor={name}>{label}</label>
      <input id={name} name={name} aria-describedby={helpId(name, help)} required {...rest} />
      {help && (
        <p className="soft small" id={helpId(name, help)}>
          {help}
        </p>
      )}
    </div>
  );
}

export function Area({ name, label, help, ...rest }: AreaProps) {
  return (
    <div className="field">
      <label htmlFor={name}>{label}</label>
      <textarea id={name} name={name} aria-describedby={helpId(name, help)} required {...rest} />
      {help && (
        <p className="soft small" id={helpId(name, help)}>
          {help}
        </p>
      )}
    </div>
  );
}

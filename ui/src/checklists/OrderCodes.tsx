import { useState } from "react";

import { api } from "../shared/api";
import { Notice } from "../shared/Notice";
import { useSubmit } from "../shared/useSubmit";

const SYSTEMS: Record<string, string> = {
  "http://www.cms.gov/Medicare/Coding/HCPCSReleaseCodeSets": "HCPCS",
  "http://www.ama-assn.org/go/cpt": "CPT",
  "http://www.nlm.nih.gov/research/umls/rxnorm": "RxNorm",
  "http://snomed.info/sct": "SNOMED CT",
  "http://www.cms.gov/Medicare/Coding/ICD10": "ICD-10-PCS",
};

interface Props {
  checklist: string;
  codes: string[];
  canChange: boolean;
  onChanged: (message: string) => Promise<void>;
}

export function OrderCodes({ checklist, codes, canChange, onChanged }: Props) {
  const [code, setCode] = useState("");
  const [system, setSystem] = useState(Object.keys(SYSTEMS)[0] ?? "");
  const save = async (next: string[], message: string) => {
    await api("PATCH", `/checklists/${checklist}/order-codes`, { codes: next });
    await onChanged(message);
  };
  const { busy, problem, submit } = useSubmit(async () => {
    await save([...codes, `${system}|${code.trim()}`], "Order code added.");
    setCode("");
  });

  return (
    <section className="panel stack" aria-label="Order codes">
      <div>
        <h2>Orders to look for</h2>
        <p className="soft">
          When a doctor orders this treatment in the EHR, the order carries a code. List the codes
          your clinic uses, and new orders with one of them are added to the work list.
        </p>
      </div>
      {codes.length === 0 ? (
        <p>No codes yet, so the authorization team starts each request by hand.</p>
      ) : (
        <ul className="codes">
          {codes.map((one) => (
            <li key={one}>
              <CodeName code={one} />
              {canChange && (
                <RemoveCode
                  code={one}
                  onRemove={() =>
                    save(
                      codes.filter((other) => other !== one),
                      "Order code removed.",
                    )
                  }
                />
              )}
            </li>
          ))}
        </ul>
      )}
      {canChange && (
        <form className="actions" onSubmit={(event) => void submit(event)}>
          {problem && <Notice tone="bad">{problem}</Notice>}
          <div className="field">
            <label htmlFor="code-system">Kind of code</label>
            <select
              id="code-system"
              value={system}
              onChange={(event) => setSystem(event.target.value)}
            >
              {Object.entries(SYSTEMS).map(([id, name]) => (
                <option key={id} value={id}>
                  {name}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="order-code">Code</label>
            <input
              id="order-code"
              required
              maxLength={20}
              pattern="\s*[A-Za-z0-9.\-]+\s*"
              value={code}
              onChange={(event) => setCode(event.target.value)}
            />
          </div>
          <button className="btn" disabled={busy}>
            Add code
          </button>
        </form>
      )}
    </section>
  );
}

function split(code: string): [string, string] {
  const at = code.lastIndexOf("|");
  const system = code.slice(0, at);
  return [SYSTEMS[system] ?? system, code.slice(at + 1)];
}

function CodeName({ code }: { code: string }) {
  const [system, value] = split(code);
  return (
    <span>
      {system} <strong>{value}</strong>
    </span>
  );
}

function RemoveCode({ code, onRemove }: { code: string; onRemove: () => Promise<void> }) {
  const { busy, problem, submit } = useSubmit(onRemove);
  return (
    <>
      <button
        className="link"
        disabled={busy}
        aria-label={`Remove ${split(code).join(" ")}`}
        onClick={(event) => void submit(event)}
      >
        Remove
      </button>
      {problem && <span className="bad">{problem}</span>}
    </>
  );
}

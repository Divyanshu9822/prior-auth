import { useState } from "react";

import { api } from "../shared/api";
import type { Role } from "../shared/types";
import { ROLE_ORDER, ROLES } from "../shared/words";
import { ConfirmDialog } from "./ConfirmDialog";

export function AddPerson({
  onAdded,
  onClose,
}: {
  onAdded: (name: string) => Promise<void>;
  onClose: () => void;
}) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("specialist");

  async function add(confirm: string) {
    await api("POST", "/people", { name, email, roles: [role], confirm });
    await onAdded(name);
  }

  return (
    <ConfirmDialog
      title="Add a person"
      button="Add and send invite"
      onConfirm={add}
      onClose={onClose}
    >
      <p className="soft">They get an email with a link to choose their own password.</p>
      <div className="field">
        <label htmlFor="new-name">Name</label>
        <input
          id="new-name"
          required
          maxLength={120}
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
      </div>
      <div className="field">
        <label htmlFor="new-email">Work email</label>
        <input
          id="new-email"
          type="email"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
      </div>
      <div className="field">
        <label htmlFor="new-role">Role</label>
        <select id="new-role" value={role} onChange={(e) => setRole(e.target.value as Role)}>
          {ROLE_ORDER.map((id) => (
            <option key={id} value={id}>
              {ROLES[id]}
            </option>
          ))}
        </select>
      </div>
    </ConfirmDialog>
  );
}

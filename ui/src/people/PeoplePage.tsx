import { useQuery, useQueryClient } from "@tanstack/react-query";
import { UserPlus } from "lucide-react";
import { useState } from "react";

import { api, messageOf } from "../shared/api";
import { Notice } from "../shared/Notice";
import { usePerson } from "../shared/session";
import { useToast } from "../shared/Toast";
import type { Colleague, Role } from "../shared/types";
import { ROLE_ORDER, ROLES } from "../shared/words";
import { AddPerson } from "./AddPerson";
import { ConfirmDialog } from "./ConfirmDialog";

interface RoleChange {
  person: Colleague;
  role: Role;
  give: boolean;
}

type Open =
  | { kind: "add" }
  | { kind: "roles" }
  | { kind: "link"; person: Colleague }
  | { kind: "switch"; person: Colleague };

const sameChange = (a: RoleChange, person: Colleague, role: Role) =>
  a.person.id === person.id && a.role === role;

/** An administrator never sees patients, so that role cannot be combined with the others. */
const clashes = (role: Role, held: Role[]) =>
  held.some((other) => (other === "administrator") !== (role === "administrator"));

export function PeoplePage() {
  const me = usePerson();
  const cache = useQueryClient();
  const { say } = useToast();
  const [changes, setChanges] = useState<RoleChange[]>([]);
  const [open, setOpen] = useState<Open | null>(null);
  const people = useQuery({
    queryKey: ["people"],
    queryFn: () => api<Colleague[]>("GET", "/people"),
  });

  const close = () => setOpen(null);

  async function finish(message: string) {
    await cache.invalidateQueries({ queryKey: ["people"] });
    say(message);
  }

  const rolesAfter = (person: Colleague) =>
    ROLE_ORDER.filter(
      (role) =>
        person.roles.includes(role) !== changes.some((change) => sameChange(change, person, role)),
    );

  function flip(person: Colleague, role: Role) {
    setChanges((now) =>
      now.some((change) => sameChange(change, person, role))
        ? now.filter((change) => !sameChange(change, person, role))
        : [...now, { person, role, give: !person.roles.includes(role) }],
    );
  }

  async function saveRoles(confirm: string) {
    await api("POST", "/people/roles", {
      changes: changes.map(({ person, role, give }) => ({ user_id: person.id, role, give })),
      confirm,
    });
    setChanges([]);
    await finish("Roles saved.");
  }

  async function sendLink(person: Colleague, confirm: string) {
    await api("POST", `/people/${person.id}/password-link`, { confirm });
    await finish(`A password link was sent to ${person.name}.`);
  }

  async function switchAccount(person: Colleague, confirm: string) {
    await api("POST", `/people/${person.id}/active`, { active: !person.active, confirm });
    await finish(`${person.name}'s account is ${person.active ? "off" : "on"}.`);
  }

  return (
    <div className="page-body">
      <div className="page-head">
        <div>
          <h1>People</h1>
          <p className="soft">
            Administrators cannot open patient records or hold another role, and cannot change their
            own.
          </p>
        </div>
        <button className="btn main" onClick={() => setOpen({ kind: "add" })}>
          <UserPlus className="icon" aria-hidden />
          Add a person
        </button>
      </div>
      {people.isError && <Notice tone="bad">{messageOf(people.error)}</Notice>}
      {people.data && (
        <div className="table-wrap people" tabIndex={0} role="region" aria-label="People">
          <table>
            <thead>
              <tr>
                <th scope="col">Name</th>
                {ROLE_ORDER.map((role) => (
                  <th key={role} scope="col">
                    {ROLES[role]}
                  </th>
                ))}
                <th scope="col">Account</th>
              </tr>
            </thead>
            <tbody>
              {people.data.map((person) => (
                <tr key={person.id} className={person.active ? "" : "off"}>
                  <td>
                    <strong>{person.name}</strong>
                    {person.id === me.id && " (you)"}
                    {!person.active && " (off)"}
                    <div className="soft small">{person.email}</div>
                  </td>
                  {ROLE_ORDER.map((role) => {
                    const held = rolesAfter(person);
                    return (
                      <td key={role}>
                        <input
                          type="checkbox"
                          name={`${person.id}-${role}`}
                          aria-label={`${person.name}: ${ROLES[role]}`}
                          disabled={person.id === me.id || clashes(role, held)}
                          checked={held.includes(role)}
                          onChange={() => flip(person, role)}
                        />
                      </td>
                    );
                  })}
                  <td>
                    {person.id !== me.id && (
                      <div className="row-actions">
                        {person.active && (
                          <button
                            className="link"
                            aria-label={`Send password link to ${person.name}`}
                            onClick={() => setOpen({ kind: "link", person })}
                          >
                            Send password link
                          </button>
                        )}
                        <button
                          className="link"
                          aria-label={`Turn ${person.active ? "off" : "on"} the account of ${person.name}`}
                          onClick={() => setOpen({ kind: "switch", person })}
                        >
                          Turn {person.active ? "off" : "on"}
                        </button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {changes.length > 0 && (
        <div className="unsaved" role="status">
          <span>
            {changes.length} role {changes.length === 1 ? "change" : "changes"} not saved
          </span>
          <button className="btn main" onClick={() => setOpen({ kind: "roles" })}>
            Review and save
          </button>
          <button className="btn" onClick={() => setChanges([])}>
            Discard
          </button>
        </div>
      )}
      {open?.kind === "add" && (
        <AddPerson onAdded={(name) => finish(`${name} was added and invited.`)} onClose={close} />
      )}
      {open?.kind === "roles" && (
        <ConfirmDialog
          title="Save role changes"
          button="Save changes"
          onConfirm={saveRoles}
          onClose={close}
        >
          <ul className="bullets">
            {changes.map(({ person, role, give }) => (
              <li key={person.id + role}>
                {give ? "Give" : "Remove"} <strong>{ROLES[role]}</strong>: {person.name}
              </li>
            ))}
          </ul>
        </ConfirmDialog>
      )}
      {open?.kind === "link" && (
        <ConfirmDialog
          title={`Send a password link to ${open.person.name}?`}
          button="Send link"
          onConfirm={(confirm) => sendLink(open.person, confirm)}
          onClose={close}
        >
          <p>It goes to {open.person.email}. You will not see the link or their password.</p>
        </ConfirmDialog>
      )}
      {open?.kind === "switch" && (
        <ConfirmDialog
          title={`Turn ${open.person.active ? "off" : "on"} ${open.person.name}'s account?`}
          button={open.person.active ? "Turn off" : "Turn on"}
          onConfirm={(confirm) => switchAccount(open.person, confirm)}
          onClose={close}
        >
          <p>
            {open.person.active
              ? "They are signed out at once and cannot sign in. Their work and history stay."
              : "They can sign in again with the roles they had."}
          </p>
        </ConfirmDialog>
      )}
    </div>
  );
}

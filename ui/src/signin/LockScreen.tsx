import { useEffect, useRef, useState } from "react";

import { Notice } from "../shared/Notice";
import { useSession } from "../shared/session";
import type { Person } from "../shared/types";
import { useSubmit } from "../shared/useSubmit";
import { Gate } from "./Gate";

export function LockScreen({ person }: { person: Person }) {
  const { session, signIn, forgetLocked } = useSession();
  const [password, setPassword] = useState("");
  const { busy, problem, submit } = useSubmit(() => signIn(person.email, password));
  const field = useRef<HTMLInputElement>(null);

  useEffect(() => field.current?.focus(), []);

  return (
    <Gate title="Screen locked">
      <p className="soft">Patient information is hidden. {person.name}, sign in to continue.</p>
      <form className="stack" onSubmit={(event) => void submit(event)}>
        {problem && <Notice tone="bad">{problem}</Notice>}
        <input type="hidden" autoComplete="username" value={person.email} readOnly />
        <div className="field">
          <label htmlFor="password">Password</label>
          <input
            ref={field}
            id="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
          {session.demo && (
            <p className="soft small">
              Demo password: <code>{session.demo.password}</code>
            </p>
          )}
        </div>
        <button className="btn main" disabled={busy}>
          Unlock
        </button>
        <button className="btn plain" type="button" onClick={forgetLocked}>
          Sign in as someone else
        </button>
      </form>
    </Gate>
  );
}

import { useState } from "react";
import { Link } from "react-router";

import { Notice } from "../shared/Notice";
import { useSession } from "../shared/session";
import { useSubmit } from "../shared/useSubmit";
import { ROLES } from "../shared/words";
import { Gate } from "./Gate";

export function SignIn() {
  const { session, signIn } = useSession();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { busy, problem, submit } = useSubmit(() => signIn(email, password));

  return (
    <Gate title="Sign in">
      <form className="stack" onSubmit={(event) => void submit(event)}>
        {problem && <Notice tone="bad">{problem}</Notice>}
        <div className="field">
          <label htmlFor="email">Email</label>
          <input
            id="email"
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="password">Password</label>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </div>
        <button className="btn main" disabled={busy}>
          {busy ? "Signing in" : "Sign in"}
        </button>
        <Link to="/forgot-password">Forgot your password?</Link>
      </form>
      {session.demo && (
        <div className="demo-accounts">
          <h2>Try the demo as</h2>
          <ul>
            {session.demo.people.map((person) => (
              <li key={person.email}>
                <button
                  className="pick"
                  type="button"
                  onClick={() => {
                    setEmail(person.email);
                    setPassword(session.demo?.password ?? "");
                  }}
                >
                  <strong>{person.name}</strong>
                  <span className="soft small">{person.roles.map((r) => ROLES[r]).join(", ")}</span>
                </button>
              </li>
            ))}
          </ul>
          <p className="soft small">
            Everyone uses the password <code>{session.demo.password}</code>
          </p>
        </div>
      )}
    </Gate>
  );
}

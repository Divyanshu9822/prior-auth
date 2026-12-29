import { useState } from "react";
import { Link } from "react-router";

import { api } from "../shared/api";
import { Notice } from "../shared/Notice";
import { useSession } from "../shared/session";
import { useSubmit } from "../shared/useSubmit";
import { Gate } from "./Gate";

export function ForgotPassword() {
  const { session } = useSession();
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const { busy, problem, submit } = useSubmit(async () => {
    await api("POST", "/password-links", { email });
    setSent(true);
  });

  return (
    <Gate title="Reset your password">
      {sent ? (
        <div className="stack">
          <Notice tone="good">
            If this email has an account, a link is on its way. It works once, for 30 minutes.
          </Notice>
          {session.mode === "demo" && (
            <p>In the demo, emails land in a test inbox at port 8025 on this computer.</p>
          )}
        </div>
      ) : (
        <form className="stack" onSubmit={(event) => void submit(event)}>
          {problem && <Notice tone="bad">{problem}</Notice>}
          <div className="field">
            <label htmlFor="email">Your work email</label>
            <input
              id="email"
              type="email"
              autoComplete="username"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
          </div>
          <button className="btn main" disabled={busy}>
            Send a link
          </button>
        </form>
      )}
      <Link to="/">Back to sign in</Link>
    </Gate>
  );
}

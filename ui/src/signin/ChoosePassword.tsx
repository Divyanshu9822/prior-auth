import { useEffect, useState } from "react";
import { Link } from "react-router";

import { api, ApiError } from "../shared/api";
import { Notice } from "../shared/Notice";
import { useSubmit } from "../shared/useSubmit";
import { Gate } from "./Gate";

const SHORTEST = 15;

export function ChoosePassword() {
  // The link's secret sits after the #, which browsers never send to a server.
  const [token] = useState(() => location.hash.slice(1));
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [done, setDone] = useState(false);
  const { busy, problem, submit } = useSubmit(async () => {
    if (password !== again) throw new ApiError(0, "The passwords don't match. Type them again.");
    await api("POST", "/password", { token, password });
    setDone(true);
  });

  useEffect(() => {
    history.replaceState(null, "", location.pathname);
  }, []);

  if (done)
    return (
      <Gate title="Your password is ready">
        <Notice tone="good">You were signed out everywhere else. Sign in with the new one.</Notice>
        <Link to="/">Go to sign in</Link>
      </Gate>
    );
  if (!token)
    return (
      <Gate title="This link is incomplete">
        <p>Open the link from the email again, or ask for a new one.</p>
        <Link to="/forgot-password">Ask for a new link</Link>
      </Gate>
    );
  return (
    <Gate title="Choose a password">
      <form className="stack" onSubmit={(event) => void submit(event)}>
        {problem && <Notice tone="bad">{problem}</Notice>}
        <div className="field">
          <label htmlFor="new-password">New password</label>
          <input
            id="new-password"
            type="password"
            autoComplete="new-password"
            aria-describedby="password-help"
            required
            minLength={SHORTEST}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
          <p className="soft small" id="password-help">
            At least {SHORTEST} characters. A few random words are easy to remember and hard to
            guess.
          </p>
        </div>
        <div className="field">
          <label htmlFor="again">Confirm new password</label>
          <input
            id="again"
            type="password"
            autoComplete="new-password"
            required
            value={again}
            onChange={(event) => setAgain(event.target.value)}
          />
        </div>
        <button className="btn main" disabled={busy}>
          Save password
        </button>
      </form>
    </Gate>
  );
}

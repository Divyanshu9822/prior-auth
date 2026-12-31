import { useQueryClient } from "@tanstack/react-query";
import { Copy } from "lucide-react";
import { useState } from "react";

import { api, messageOf } from "../shared/api";
import { showTime } from "../shared/dates";
import { Notice } from "../shared/Notice";
import { useToast } from "../shared/Toast";
import { KEY, type PublicKey } from "./ehr";

/** The key pair for signing in to the EHR. Only the public half ever reaches the screen. */
export function EhrKey({ made, demo }: { made: PublicKey | null; demo: boolean }) {
  const cache = useQueryClient();
  const { say } = useToast();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function create() {
    setBusy(true);
    setProblem(null);
    try {
      await api("POST", "/clinic/ehr/key");
      await cache.invalidateQueries({ queryKey: KEY });
    } catch (error) {
      setProblem(messageOf(error));
    } finally {
      setBusy(false);
    }
  }

  const text = made ? JSON.stringify({ keys: [made.public] }, null, 2) : "";
  return (
    <div className="field">
      {made ? (
        <>
          <label htmlFor="public-key">Public key</label>
          <textarea id="public-key" className="key-text" readOnly rows={5} value={text} />
          <p className="soft small">
            Made {showTime(made.created_at)}. Give it to the EHR&apos;s team when they register the
            app. The private key stays on the server.
          </p>
        </>
      ) : (
        <p className="soft small">
          <strong>Public key.</strong> Create a key, then give it to the EHR&apos;s team when they
          register the app. The private key stays on the server.
        </p>
      )}
      {problem && <Notice tone="bad">{problem}</Notice>}
      <div className="actions">
        {made && (
          <button
            className="btn"
            type="button"
            onClick={() =>
              navigator.clipboard.writeText(text).then(
                () => say("Public key copied."),
                () => say("Could not copy. Select the text and copy it."),
              )
            }
          >
            <Copy className="icon" aria-hidden />
            Copy public key
          </button>
        )}
        <button className="btn" type="button" disabled={busy || demo} onClick={create}>
          {made ? "Create a new key" : "Create a key"}
        </button>
      </div>
    </div>
  );
}

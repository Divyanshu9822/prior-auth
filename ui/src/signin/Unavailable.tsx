import { Gate } from "./Gate";

export function Unavailable() {
  return (
    <Gate title="Prior Authorization is unavailable">
      <p>It may still be starting. Wait a moment, then try again.</p>
      <button className="btn main" onClick={() => location.reload()}>
        Try again
      </button>
    </Gate>
  );
}

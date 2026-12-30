import { LoaderCircle } from "lucide-react";

import { useStep } from "./useBackground";

/** One line about what is running for a request. Nothing when nothing is. */
export function StepLine({ id }: { id: string }) {
  const step = useStep(id);
  if (!step) return null;
  return (
    <div className="step soft small num">
      <LoaderCircle className="icon turning" aria-hidden />
      {step}
    </div>
  );
}

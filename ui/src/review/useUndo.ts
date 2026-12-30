import { messageOf } from "../shared/api";
import { useToast } from "../shared/Toast";
import type { Item, OpenRequest } from "../shared/types";
import type { Send } from "./useReview";

/** Takes back the last answer. It fits only right after it, while nothing else has changed. */
export function useUndo(send: Send, onReturn: (answer: OpenRequest, item: string) => void) {
  const { say } = useToast();
  return (item: Item, after: OpenRequest) => () => {
    void send(`/items/${item.id}/undo`, { version: after.request.version }).then(
      (answer) => {
        say(`Taken back: ${item.title}`);
        onReturn(answer, item.id);
      },
      (error: unknown) => say(messageOf(error)),
    );
  };
}

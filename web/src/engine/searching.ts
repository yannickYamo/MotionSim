// Whether the search for the load a part carries is on its way. The bench day and the search
// share the one engine: side by side each takes the time of both (measured on the washing
// machine: the search 16 s alone, 42 s beside the bench day), so the bench day waits for it.

export const searching = { on: false };

/** Resolves once no search is on its way, or at once when stopped. */
export function searchSettled(stop: AbortSignal): Promise<void> {
  return new Promise((done) => {
    const look = () => (stop.aborted || !searching.on ? done() : void setTimeout(look, 200));
    look();
  });
}

// The question the power path asks of the engine, on its own so the page's tests can answer it
// themselves (tests/pathask.quiet.ts): an answer given at once is taken at once.

import { api } from "../api";
import type { PathAnswer } from "../api";

export const askPath = (body: unknown): PathAnswer | Promise<PathAnswer> => api.path(body);

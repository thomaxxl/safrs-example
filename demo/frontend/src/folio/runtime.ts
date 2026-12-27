import { createContext, useContext, type ComponentType } from "react";
import type { Row } from "./resources";

export type ComparisonProps = {
  period: { id: string; run: string };
  linked: (row: Row) => void;
  euro: (amount: number | null) => string;
};

// The launcher chooses the integration. Ledger contents and URL parameters
// never switch the transport, persistence, or access policy.
export type Runtime =
  | { mode: "playbook"; Comparison: ComponentType<ComparisonProps> }
  | { mode: "demo"; currentWorkspace: (signal: AbortSignal) => Promise<unknown> };

export const FolioRuntime = createContext<Runtime | null>(null);

export function useRuntime() {
  const runtime = useContext(FolioRuntime);
  if (!runtime) throw Error("Folio runtime is missing");
  return runtime;
}

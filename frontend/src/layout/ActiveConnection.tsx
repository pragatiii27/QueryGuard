import { createContext, type ReactNode, useContext, useMemo, useState } from "react";
import { useConnections } from "../api/hooks";
import type { Connection } from "../api/types";

type Active = {
  connections: Connection[];
  active: Connection | undefined;
  isLoading: boolean;
  select: (id: string) => void;
};

const ActiveContext = createContext<Active | null>(null);

/** The database that new questions go to. */
export function ActiveConnectionProvider({ children }: { children: ReactNode }) {
  const { data, isPending } = useConnections();
  const [selected, select] = useState<string>();
  const value = useMemo(() => {
    const connections = data?.items ?? [];
    const active = connections.find(({ id }) => id === selected) ?? connections[0];
    return { connections, active, isLoading: isPending, select };
  }, [data, isPending, selected]);
  return <ActiveContext value={value}>{children}</ActiveContext>;
}

export function useActiveConnection(): Active {
  const active = useContext(ActiveContext);
  if (!active) throw new Error("useActiveConnection needs an ActiveConnectionProvider");
  return active;
}

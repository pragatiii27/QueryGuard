import { useQuery } from "@tanstack/react-query";
import { createContext, type ReactNode, useContext, useMemo, useState } from "react";
import { api } from "../api/client";
import type { Page, Workspace } from "../api/types";
import { ErrorMessage } from "../ui/forms";
import { Loading } from "../ui/page";

type Workspaces = {
  current: Workspace;
  all: Workspace[];
  select: (id: string) => void;
};

const WorkspaceContext = createContext<Workspaces | null>(null);
const STORAGE_KEY = "queryguard.workspace";

function remembered(): string | null {
  try {
    return localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

/** The choice is only a convenience. The API checks membership on every request. */
export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const [selected, setSelected] = useState(remembered);
  const { data, error } = useQuery({
    queryKey: ["workspaces"],
    queryFn: () => api<Page<Workspace>>("/workspaces?limit=100"),
  });

  const all = data?.items;
  const current = all?.find((workspace) => workspace.id === selected) ?? all?.[0];
  const value = useMemo(() => {
    if (!all || !current) return null;
    const select = (id: string) => {
      setSelected(id);
      try {
        localStorage.setItem(STORAGE_KEY, id);
      } catch {
        // Private browsing can block storage. The choice then lasts until reload.
      }
    };
    return { current, all, select };
  }, [all, current]);

  if (error) return <ErrorMessage error={error} />;
  if (!value) return <Loading />;
  return <WorkspaceContext value={value}>{children}</WorkspaceContext>;
}

export function useWorkspaces(): Workspaces {
  const workspaces = useContext(WorkspaceContext);
  if (!workspaces) throw new Error("useWorkspaces needs a WorkspaceProvider");
  return workspaces;
}

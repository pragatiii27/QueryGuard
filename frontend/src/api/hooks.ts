import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { useWorkspaces } from "../auth/WorkspaceProvider";
import { api } from "./client";
import type { Connection, LlmStatus, Page, QueryDetail, QueryStatus } from "./types";

const POLL_MS = 700;
const WORKING: QueryStatus[] = ["queued", "generating", "validating", "executing", "explaining"];

export const isWorking = (status: QueryStatus) => WORKING.includes(status);

/**
 * Read something from the current workspace. The workspace ID is part of the cache key, so
 * switching workspaces can never show the other one's data.
 */
export function useWorkspaceQuery<T>(path: string, options: { enabled?: boolean } = {}) {
  const workspaceId = useWorkspaces().current.id;
  return useQuery({
    queryKey: ["workspace", workspaceId, path],
    queryFn: () => api<T>(path, { workspaceId }),
    ...options,
  });
}

/** Change something in the current workspace, then reload everything shown from it. */
export function useWorkspaceMutation<T, V = void>(
  request: (input: V) => { path: string; method: string; body?: unknown },
  onSuccess?: (result: T) => void,
) {
  const workspaceId = useWorkspaces().current.id;
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: V) => {
      const { path, ...options } = request(input);
      return api<T>(path, { ...options, workspaceId });
    },
    onSuccess: (result) => {
      onSuccess?.(result);
      return queryClient.invalidateQueries({ queryKey: ["workspace", workspaceId] });
    },
  });
}

export const useConnections = () => useWorkspaceQuery<Page<Connection>>("/connections?limit=100");

export function useLlmStatus() {
  return useQuery({ queryKey: ["llm"], queryFn: () => api<LlmStatus>("/llm/status") });
}

/** Follow one query until it is done. */
export function useQueryDetail(id: string | undefined) {
  const workspaceId = useWorkspaces().current.id;
  return useQuery({
    queryKey: ["workspace", workspaceId, "query", id],
    queryFn: () => api<QueryDetail>(`/queries/${id}`, { workspaceId }),
    enabled: id !== undefined,
    refetchInterval: ({ state }) =>
      state.data && !isWorking(state.data.status) ? false : state.error ? false : POLL_MS,
  });
}

/** Start a query and open its page. */
export function useStartQuery<V = void>(
  request: (input: V) => { path: string; method: string; body?: unknown },
) {
  const navigate = useNavigate();
  return useWorkspaceMutation<QueryDetail, V>(request, (query) => navigate(`/ask/${query.id}`));
}

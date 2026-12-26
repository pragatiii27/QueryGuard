import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { api, changePassword, type User } from "../api/client";
import type { Workspace } from "../api/types";
import { useAuth } from "../auth/AuthProvider";
import { useWorkspaces } from "../auth/WorkspaceProvider";
import { useLlmStatus } from "../api/hooks";
import { AiSetup } from "../ui/AiSetup";
import { Button, ErrorMessage, Field, value } from "../ui/forms";
import { PageTitle, Panel } from "../ui/page";

type SectionProps = {
  title: string;
  action: string;
  done: string;
  save: (form: FormData) => Promise<unknown>;
  resetAfter?: boolean;
  children: ReactNode;
};

function Section({ title, action, done, save, resetAfter, children }: SectionProps) {
  const submit = useMutation({
    mutationFn: ({ form }: { form: FormData; element: HTMLFormElement }) => save(form),
    onSuccess: (_result, { element }) => {
      if (resetAfter) element.reset();
    },
  });
  return (
    <Panel title={title}>
      <form
        aria-label={title}
        className="max-w-md space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          const element = event.currentTarget;
          submit.mutate({ form: new FormData(element), element });
        }}
      >
        {children}
        <ErrorMessage error={submit.error} />
        {submit.isSuccess && (
          <p role="status" className="text-sm text-brand">
            {done}
          </p>
        )}
        <Button kind="primary" type="submit" disabled={submit.isPending}>
          {action}
        </Button>
      </form>
    </Panel>
  );
}

export function Settings() {
  const { user, setUser } = useAuth();
  const { select } = useWorkspaces();
  const queryClient = useQueryClient();

  async function saveProfile(form: FormData) {
    const body = { display_name: value(form, "name") };
    setUser(await api<User>("/auth/me", { method: "PATCH", body }));
  }

  async function createWorkspace(form: FormData) {
    const body = { name: value(form, "workspace") };
    const workspace = await api<Workspace>("/workspaces", { method: "POST", body });
    await queryClient.invalidateQueries({ queryKey: ["workspaces"] });
    select(workspace.id);
  }

  return (
    <>
      <PageTitle title="Settings" />
      <div className="space-y-4">
        <AiProvider />
        <Section title="Profile" action="Save" done="Saved." save={saveProfile}>
          <p className="text-sm text-muted">{user?.email}</p>
          <Field label="Name" name="name" defaultValue={user?.display_name} maxLength={120} />
        </Section>
        <Section
          title="Password"
          action="Change password"
          done="Password changed. Other browsers are signed out."
          save={(form) => changePassword(value(form, "current"), value(form, "new"))}
          resetAfter
        >
          <Field
            label="Current password"
            name="current"
            type="password"
            autoComplete="current-password"
          />
          <Field
            label="New password"
            name="new"
            type="password"
            autoComplete="new-password"
            minLength={12}
            maxLength={128}
            hint="At least 12 characters"
          />
        </Section>
        <Section
          title="New workspace"
          action="Create workspace"
          done="Created. You are in it now."
          save={createWorkspace}
          resetAfter
        >
          <Field label="Workspace name" name="workspace" maxLength={120} />
        </Section>
      </div>
    </>
  );
}

function AiProvider() {
  const { data } = useLlmStatus();
  const test = useMutation({
    mutationFn: () => api<{ is_ok: boolean; message: string }>("/llm/test", { method: "POST" }),
  });
  if (!data?.is_configured) return <AiSetup />;
  return (
    <Panel title="AI provider">
      <p>
        {data.model} <span className="text-muted">({data.provider?.replaceAll("_", " ")})</span>
      </p>
      <p className="mt-1 mb-4 text-sm text-muted">
        Set in the .env file. The key stays on the server and is never sent to this page.
      </p>
      <Button onClick={() => test.mutate()} disabled={test.isPending}>
        {test.isPending ? "Testing..." : "Test the AI connection"}
      </Button>
      {test.data && (
        <p role="status" className={`mt-2 text-sm ${test.data.is_ok ? "text-brand" : "text-bad"}`}>
          {test.data.message}
        </p>
      )}
      <ErrorMessage error={test.error} />
    </Panel>
  );
}

import { useState } from "react";
import { useConnections, useWorkspaceMutation, useWorkspaceQuery } from "../api/hooks";
import type { Connection, Notice as NoticeType, Schema, SchemaTable } from "../api/types";
import { useWorkspaces } from "../auth/WorkspaceProvider";
import { Button, ErrorMessage, Field, Notice, value } from "../ui/forms";
import { formatWhen } from "../ui/format";
import { Dialog, Empty, Loading, PageTitle, Panel } from "../ui/page";
import { ConnectionStatus } from "../ui/status";

export function Connections() {
  const { current } = useWorkspaces();
  const list = useConnections();
  const [isAdding, setIsAdding] = useState(false);
  const canManage = current.role !== "member";
  const addDemo = useWorkspaceMutation(() => ({ path: "/connections/demo", method: "POST" }));

  const connections = list.data?.items ?? [];
  const hasDemo = connections.some((connection) => connection.is_demo);
  return (
    <>
      <PageTitle title="Database connections">
        {canManage && list.data && !hasDemo && (
          <Button onClick={() => addDemo.mutate()} disabled={addDemo.isPending}>
            Add demo database
          </Button>
        )}
        {canManage && (
          <Button kind="primary" onClick={() => setIsAdding(true)}>
            Add connection
          </Button>
        )}
      </PageTitle>
      <ErrorMessage error={list.error ?? addDemo.error} />
      {isAdding && <AddConnection onClose={() => setIsAdding(false)} />}
      {list.isPending && <Loading />}
      {list.data && connections.length === 0 && (
        <Panel>
          <Empty>No databases yet. Add your own, or start with the demo shop.</Empty>
        </Panel>
      )}
      <ul className="space-y-4">
        {connections.map((connection) => (
          <li key={connection.id}>
            <ConnectionPanel connection={connection} canManage={canManage} />
          </li>
        ))}
      </ul>
    </>
  );
}

type PanelProps = { connection: Connection; canManage: boolean };

function ConnectionPanel({ connection, canManage }: PanelProps) {
  const [isDeleting, setIsDeleting] = useState(false);
  const [showTables, setShowTables] = useState(false);
  const path = `/connections/${connection.id}`;
  const test = useWorkspaceMutation<{ problem: NoticeType | null }>(() => ({
    path: `${path}/test`,
    method: "POST",
  }));
  const remove = useWorkspaceMutation(() => ({ path, method: "DELETE" }));
  const share = useWorkspaceMutation<unknown, boolean>((isOn) => ({
    path,
    method: "PATCH",
    body: { share_results_with_llm: isOn },
  }));
  const checked = connection.last_checked_at;
  return (
    <Panel
      title={connection.name}
      action={
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => test.mutate()} disabled={test.isPending}>
            {test.isPending ? "Testing..." : "Test"}
          </Button>
          <Button aria-expanded={showTables} onClick={() => setShowTables(!showTables)}>
            {showTables ? "Hide tables" : "Tables"}
          </Button>
          {canManage && <Button onClick={() => setIsDeleting(true)}>Delete</Button>}
        </div>
      }
    >
      <div className="flex flex-wrap items-center gap-x-6 gap-y-1 text-sm">
        <ConnectionStatus status={connection.status} />
        <span className="break-all text-muted">
          PostgreSQL, {connection.database_name} on {connection.host}:{connection.port}
        </span>
        {checked && <span className="text-muted">Checked {formatWhen(checked)}</span>}
      </div>
      <label className="mt-4 flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          className="mt-0.5 size-4 accent-(--brand)"
          checked={connection.share_results_with_llm}
          disabled={!canManage || share.isPending}
          onChange={(event) => share.mutate(event.target.checked)}
        />
        <span>
          Let the AI read result rows to explain them
          <span className="block text-muted">
            When off, only table and column names go to the AI provider.
          </span>
        </span>
      </label>
      <div className="mt-3 space-y-2 empty:hidden">
        {connection.warnings.map((warning) => (
          <Notice key={warning.code}>
            {warning.message} Queries still run read-only, but a login that can only read is safer.
          </Notice>
        ))}
        {test.data?.problem && (
          <p role="alert" className="text-sm text-bad">
            {test.data.problem.message}
          </p>
        )}
        <ErrorMessage error={test.error ?? share.error} />
      </div>
      {showTables && <Tables connection={connection} canManage={canManage} />}
      {isDeleting && (
        <Dialog title={`Delete ${connection.name}?`} onClose={() => setIsDeleting(false)}>
          <p className="mb-4">
            This also deletes its saved queries. The query history stays. Nothing changes in the
            database itself.
          </p>
          <ErrorMessage error={remove.error} />
          <div className="flex gap-2">
            <Button kind="danger" onClick={() => remove.mutate()} disabled={remove.isPending}>
              Yes, delete
            </Button>
            <Button onClick={() => setIsDeleting(false)}>Cancel</Button>
          </div>
        </Dialog>
      )}
    </Panel>
  );
}

const fullName = (table: SchemaTable) => `${table.schema_name}.${table.name}`;

function Tables({ connection, canManage }: PanelProps) {
  const path = `/connections/${connection.id}`;
  const schema = useWorkspaceQuery<Schema>(`${path}/schema`);
  const refresh = useWorkspaceMutation(() => ({ path: `${path}/refresh-schema`, method: "POST" }));
  const exclude = useWorkspaceMutation<unknown, string[]>((names) => ({
    path,
    method: "PATCH",
    body: { excluded_tables: names },
  }));

  function toggle(changed: SchemaTable) {
    const hidden = schema.data?.tables.filter((table) =>
      table === changed ? table.is_included : !table.is_included,
    );
    exclude.mutate((hidden ?? []).map(fullName));
  }

  return (
    <div className="mt-4 border-t border-line pt-4 text-sm">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <p className="text-muted">
          {schema.data
            ? `Read ${formatWhen(schema.data.refreshed_at)}. Untick a table to keep it out of every question.`
            : "The tables have not been read yet."}
        </p>
        <Button onClick={() => refresh.mutate()} disabled={refresh.isPending}>
          {refresh.isPending ? "Reading..." : schema.data ? "Refresh" : "Read tables"}
        </Button>
      </div>
      <ErrorMessage error={refresh.error ?? exclude.error} />
      <ul className="divide-y divide-line">
        {schema.data?.tables.map((table) => (
          <li key={fullName(table)} className="flex items-start gap-3 py-2">
            <input
              type="checkbox"
              aria-label={`Use ${fullName(table)}`}
              className="mt-1 size-4 accent-(--brand)"
              checked={table.is_included}
              disabled={!canManage || exclude.isPending}
              onChange={() => toggle(table)}
            />
            <details className="min-w-0 flex-1">
              <summary className="cursor-pointer">
                <span className="font-medium">{fullName(table)}</span>{" "}
                <span className="text-muted">{table.columns.length} columns</span>
              </summary>
              {table.comment && <p className="mt-1 text-muted">{table.comment}</p>}
              <ul className="mt-2 space-y-1 font-mono text-[13px]">
                {table.columns.map((column) => {
                  const key = table.foreign_keys.find((k) => k.columns.includes(column.name));
                  return (
                    <li key={column.name}>
                      {column.name} <span className="text-muted">{column.type}</span>
                      {table.primary_key.includes(column.name) && (
                        <span className="text-muted"> primary key</span>
                      )}
                      {key && <span className="text-muted"> links to {key.references}</span>}
                    </li>
                  );
                })}
              </ul>
            </details>
          </li>
        ))}
      </ul>
    </div>
  );
}

function AddConnection({ onClose }: { onClose: () => void }) {
  const add = useWorkspaceMutation<Connection, FormData>(
    (form) => ({
      path: "/connections",
      method: "POST",
      body: {
        name: value(form, "name"),
        host: value(form, "host"),
        port: Number(value(form, "port")),
        database_name: value(form, "database_name"),
        username: value(form, "username"),
        password: value(form, "password"),
      },
    }),
    onClose,
  );
  return (
    <Dialog title="Add a PostgreSQL database" onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          add.mutate(new FormData(event.currentTarget));
        }}
      >
        <p className="text-sm text-muted">
          Use a login that can only read. We refuse admin logins.
        </p>
        <Field label="Name" name="name" maxLength={120} hint="What you want to call it here" />
        <Field label="Host" name="host" autoComplete="off" />
        <Field label="Port" name="port" type="number" min={1} max={65535} defaultValue={5432} />
        <Field label="Database" name="database_name" maxLength={63} autoComplete="off" />
        <Field label="Username" name="username" maxLength={63} autoComplete="off" />
        {/* "new-password" stops the browser from filling in the QueryGuard password. */}
        <Field label="Password" name="password" type="password" autoComplete="new-password" />
        <ErrorMessage error={add.error} />
        <Button kind="primary" type="submit" disabled={add.isPending}>
          {add.isPending ? "Testing..." : "Test and save"}
        </Button>
      </form>
    </Dialog>
  );
}

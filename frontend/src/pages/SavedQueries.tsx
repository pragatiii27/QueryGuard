import { useState } from "react";
import { useStartQuery, useWorkspaceMutation, useWorkspaceQuery } from "../api/hooks";
import type { Page, SavedQuery } from "../api/types";
import { useActiveConnection } from "../layout/ActiveConnection";
import { SqlBlock } from "../query/SqlBlock";
import { Button, ErrorMessage, Field, value } from "../ui/forms";
import { formatWhen } from "../ui/format";
import { Dialog, Empty, Loading, Pager, PageTitle, Panel } from "../ui/page";

const PAGE = 20;

export function SavedQueries() {
  const [offset, setOffset] = useState(0);
  const path = `/saved-queries?limit=${PAGE}&offset=${offset}`;
  const { data, error, isPending } = useWorkspaceQuery<Page<SavedQuery>>(path);
  return (
    <>
      <PageTitle title="Saved queries" />
      <ErrorMessage error={error} />
      <Panel flush>
        {isPending && <Loading />}
        {data?.items.length === 0 && (
          <Empty>Nothing saved yet. Open an answer and choose Save query.</Empty>
        )}
        <ul className="divide-y divide-line">
          {data?.items.map((saved) => (
            <Row key={saved.id} saved={saved} />
          ))}
        </ul>
        {data && <Pager total={data.total} limit={PAGE} offset={offset} onChange={setOffset} />}
      </Panel>
    </>
  );
}

function Row({ saved }: { saved: SavedQuery }) {
  const { connections } = useActiveConnection();
  const [open, setOpen] = useState<"rename" | "delete">();
  const path = `/saved-queries/${saved.id}`;
  const close = () => setOpen(undefined);
  const run = useStartQuery(() => ({ path: `${path}/run`, method: "POST" }));
  const rename = useWorkspaceMutation<unknown, string>(
    (name) => ({ path, method: "PATCH", body: { name } }),
    close,
  );
  const remove = useWorkspaceMutation(() => ({ path, method: "DELETE" }), close);
  const database = connections.find(({ id }) => id === saved.connection_id)?.name;
  return (
    <li className="px-4 py-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="font-medium break-words">{saved.name}</h2>
          <p className="text-sm text-muted">
            {database ? `${database}, saved` : "Saved"} {formatWhen(saved.created_at)}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button kind="primary" onClick={() => run.mutate()} disabled={run.isPending}>
            Run
          </Button>
          <Button onClick={() => setOpen("rename")}>Rename</Button>
          <Button onClick={() => setOpen("delete")}>Delete</Button>
        </div>
      </div>
      <details className="mt-2 text-sm">
        <summary className="cursor-pointer text-muted">Show the SQL</summary>
        <div className="mt-2">
          <SqlBlock sql={saved.sql} />
        </div>
      </details>
      <ErrorMessage error={run.error} />
      {open === "rename" && (
        <Dialog title="Rename saved query" onClose={close}>
          <form
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault();
              rename.mutate(value(new FormData(event.currentTarget), "name"));
            }}
          >
            <Field label="Name" name="name" defaultValue={saved.name} maxLength={200} />
            <ErrorMessage error={rename.error} />
            <Button kind="primary" type="submit" disabled={rename.isPending}>
              Rename
            </Button>
          </form>
        </Dialog>
      )}
      {open === "delete" && (
        <Dialog title="Delete this saved query?" onClose={close}>
          <p className="mb-4">"{saved.name}" will be gone for everyone in this workspace.</p>
          <ErrorMessage error={remove.error} />
          <div className="flex gap-2">
            <Button kind="danger" onClick={() => remove.mutate()} disabled={remove.isPending}>
              Yes, delete
            </Button>
            <Button onClick={close}>Cancel</Button>
          </div>
        </Dialog>
      )}
    </li>
  );
}

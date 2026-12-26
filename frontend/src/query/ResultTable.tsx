import { useState } from "react";
import type { Cell, Column } from "../api/types";
import { formatCell, readable } from "../ui/format";
import { Pager } from "../ui/page";

const PAGE = 25;

export function ResultTable({ columns, rows }: { columns: Column[]; rows: Cell[][] }) {
  const [offset, setOffset] = useState(0);
  return (
    <>
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Result table">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-line bg-sunken text-left">
              {columns.map((column, index) => (
                <th
                  // Two columns can have the same name.
                  key={`${index}-${column.name}`}
                  scope="col"
                  className={`px-4 py-2 font-medium whitespace-nowrap ${column.kind === "number" ? "text-right" : ""}`}
                >
                  {readable(column.name)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.slice(offset, offset + PAGE).map((row, rowIndex) => (
              <tr key={offset + rowIndex} className="border-b border-line last:border-0">
                {columns.map((column, index) => (
                  <td
                    key={`${index}-${column.name}`}
                    className={`px-4 py-2 ${column.kind === "number" ? "text-right whitespace-nowrap tabular-nums" : "max-w-96 break-words"}`}
                  >
                    {row[index] === null ? (
                      <span className="text-muted">empty</span>
                    ) : (
                      formatCell(row[index], column.kind)
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Pager total={rows.length} limit={PAGE} offset={offset} onChange={setOffset} />
    </>
  );
}

import { useMemo, useState } from "react";
import { formatDialect, postgresql } from "sql-formatter";
import { Button } from "../ui/forms";

export function CopyButton({ text, className = "" }: { text: string; className?: string }) {
  const [copied, setCopied] = useState<"yes" | "failed">();
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied("yes");
    } catch {
      setCopied("failed");
    }
  }
  return (
    <Button className={`px-2 py-1 ${className}`} onClick={copy}>
      {copied === "yes" ? "Copied" : copied === "failed" ? "Select and copy" : "Copy"}
    </Button>
  );
}

export function SqlBlock({ sql }: { sql: string }) {
  const pretty = useMemo(() => {
    try {
      return formatDialect(sql, { dialect: postgresql });
    } catch {
      // Blocked SQL can be too broken to format. Show it as it is.
      return sql;
    }
  }, [sql]);
  return (
    <div className="relative">
      <pre
        tabIndex={0}
        className="max-h-96 overflow-auto rounded-lg bg-sunken p-4 pr-20 font-mono text-[13px] leading-relaxed"
      >
        <code>{pretty}</code>
      </pre>
      <CopyButton text={pretty} className="absolute top-2 right-2" />
    </div>
  );
}

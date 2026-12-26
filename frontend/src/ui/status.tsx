import {
  Ban,
  CircleCheck,
  CircleDashed,
  CircleHelp,
  CircleX,
  LoaderCircle,
  type LucideIcon,
} from "lucide-react";
import type { Connection, QueryStatus } from "../api/types";

type Look = { label: string; icon: LucideIcon; tone: string };

const WORKING: Look = { label: "Working", icon: LoaderCircle, tone: "text-muted" };
export const QUERY_STATUS: Record<QueryStatus, Look> = {
  queued: WORKING,
  generating: WORKING,
  validating: WORKING,
  executing: WORKING,
  explaining: WORKING,
  succeeded: { label: "Answered", icon: CircleCheck, tone: "text-brand" },
  needs_clarification: { label: "Needs a reply", icon: CircleHelp, tone: "text-warn" },
  cannot_answer: { label: "Not in the data", icon: CircleHelp, tone: "text-muted" },
  rejected: { label: "Blocked", icon: Ban, tone: "text-bad" },
  failed: { label: "Failed", icon: CircleX, tone: "text-bad" },
};
const CONNECTION: Record<Connection["status"], Look> = {
  ok: { label: "Connected", icon: CircleCheck, tone: "text-brand" },
  failed: { label: "Failed", icon: CircleX, tone: "text-bad" },
  untested: { label: "Not tested yet", icon: CircleDashed, tone: "text-muted" },
};

/** Always an icon and a word, so the meaning never depends on colour alone. */
function Status({ look }: { look: Look }) {
  const Icon = look.icon;
  return (
    <span className={`inline-flex items-center gap-1.5 text-sm whitespace-nowrap ${look.tone}`}>
      <Icon size={16} aria-hidden className={look === WORKING ? "animate-spin" : ""} />
      {look.label}
    </span>
  );
}

export const QueryStatusLabel = ({ status }: { status: QueryStatus }) => (
  <Status look={QUERY_STATUS[status]} />
);
export const ConnectionStatus = ({ status }: { status: Connection["status"] }) => (
  <Status look={CONNECTION[status]} />
);

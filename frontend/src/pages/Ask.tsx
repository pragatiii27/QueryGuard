import { useParams } from "react-router";
import { isWorking, useQueryDetail } from "../api/hooks";
import { useActiveConnection } from "../layout/ActiveConnection";
import { AskBar } from "../query/AskBar";
import { QueryView } from "../query/QueryView";
import { AiSetup } from "../ui/AiSetup";
import { ErrorMessage } from "../ui/forms";
import { Loading } from "../ui/page";

export function Ask() {
  const { queryId } = useParams();
  const { active } = useActiveConnection();
  const query = useQueryDetail(queryId);
  return (
    <div className="space-y-6">
      {queryId ? (
        <h1 className="sr-only">Ask</h1>
      ) : (
        <div className="pt-[8vh]">
          <h1 className="text-4xl font-semibold tracking-tight">What do you want to know?</h1>
          {active?.is_demo && (
            <p className="mt-2 max-w-prose text-muted">
              You are asking a made-up shop. For its data, today is December 31, 2026.
            </p>
          )}
        </div>
      )}
      <AiSetup />
      <AskBar
        key={`ask-${queryId}`}
        isWorking={query.data !== undefined && isWorking(query.data.status)}
        showExamples={!queryId}
      />
      {queryId && query.isPending && <Loading />}
      <ErrorMessage error={query.error} />
      {query.data && <QueryView key={query.data.id} query={query.data} />}
    </div>
  );
}

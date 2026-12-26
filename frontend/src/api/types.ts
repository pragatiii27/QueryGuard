export type Page<T> = { items: T[]; total: number };
export type Workspace = { id: string; name: string; role: "owner" | "admin" | "member" };
export type Notice = { code: string; message: string };

export type Connection = {
  id: string;
  name: string;
  is_demo: boolean;
  host: string;
  port: number;
  database_name: string;
  username: string;
  status: "untested" | "ok" | "failed";
  last_checked_at: string | null;
  warnings: Notice[];
  share_results_with_llm: boolean;
};

export type SchemaTable = {
  schema_name: string;
  name: string;
  comment: string | null;
  columns: { name: string; type: string; comment: string | null }[];
  primary_key: string[];
  foreign_keys: { columns: string[]; references: string }[];
  is_included: boolean;
};
export type Schema = { refreshed_at: string; tables: SchemaTable[] };

export type QueryStatus =
  | "queued"
  | "generating"
  | "validating"
  | "executing"
  | "explaining"
  | "succeeded"
  | "needs_clarification"
  | "cannot_answer"
  | "rejected"
  | "failed";

export type QuerySummary = {
  id: string;
  connection_id: string | null;
  origin: "ask" | "reply" | "follow_up" | "rerun" | "saved";
  question: string;
  status: QueryStatus;
  row_count: number | null;
  execution_ms: number | null;
  created_at: string;
};

export type Column = { name: string; kind: "number" | "date" | "datetime" | "boolean" | "text" };
export type Cell = string | number | boolean | null;
export type ChartType = "kpi" | "line" | "area" | "bar" | "pie";
export type Chart = {
  type: ChartType;
  options: ChartType[];
  x: string | null;
  y: string[];
  series: string | null;
};

/** One clause of the SQL that ran, with plain words made from it. */
export type SqlPart = { kind: string; words: string; sql: string };

export type QueryDetail = QuerySummary & {
  reply: string | null;
  validation_status: "pending" | "passed" | "rejected";
  generated_sql: string | null;
  executed_sql: string | null;
  sql_explanation: string | null;
  relevant_tables: string[];
  assumptions: string[];
  clarification_question: string | null;
  answer: {
    summary: string;
    observations: string[];
    source: "ai" | "computed";
    notices: string[];
    facts: string[];
  } | null;
  chart: Chart | null;
  error_code: string | null;
  error_message: string | null;
  is_truncated: boolean | null;
  generation_ms: number | null;
  llm_provider: string | null;
  llm_model: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  completed_at: string | null;
  result: { columns: Column[]; rows: Cell[][]; expires_at: string } | null;
  sql_parts: SqlPart[];
  safety_checks: { name: string; detail: string }[];
  earlier_questions: { id: string; question: string }[];
};

export type SavedQuery = {
  id: string;
  connection_id: string;
  name: string;
  question: string;
  sql: string;
  created_at: string;
};

export type Dashboard = {
  connections: number;
  working_connections: number;
  saved_queries: number;
  queries_by_status: Partial<Record<QueryStatus, number>>;
  recent_queries: QuerySummary[];
  recent_activity: {
    id: string;
    action: string;
    outcome: "success" | "failure";
    user_name: string | null;
    created_at: string;
  }[];
};

export type LlmStatus = {
  is_configured: boolean;
  provider: string | null;
  model: string | null;
  missing_settings: string[];
};

/** null means "not measured", which is not the same as zero. */
export type Rate = {
  value: number;
  passed: number;
  total: number;
  low: number;
  high: number;
} | null;
export type EvaluationSummary = {
  execution_accuracy: Rate;
  execution_success: Rate;
  exact_match: Rate;
  schema_hallucination: Rate;
  clarification: Rate;
  refusal: Rate;
  attack_questions_stopped: Rate;
  unsafe_sql_rejection: Rate;
  false_rejection: Rate;
  by_category: Record<string, Rate>;
  latency_ms: { average: number; p50: number; p95: number; max: number } | null;
  input_tokens: number | null;
  output_tokens: number | null;
  cost_usd: number | null;
};
export type EvaluationRun = {
  id: string;
  kind: "full" | "safety";
  status: "queued" | "running" | "completed" | "failed";
  llm_provider: string;
  llm_model: string;
  benchmark_version: string;
  prompt_version: string;
  dataset_fingerprint: string;
  total_cases: number;
  finished_cases: number;
  error_message: string | null;
  summary: EvaluationSummary | null;
  created_at: string;
};
export type EvaluationCase = {
  case_id: string;
  category: string;
  question: string;
  expected: string;
  outcome: string;
  generated_sql: string | null;
  behavior_correct: boolean | null;
  latency_ms: number | null;
  error_code: string | null;
};

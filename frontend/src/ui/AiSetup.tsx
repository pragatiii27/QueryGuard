import { useLlmStatus } from "../api/hooks";
import { Panel } from "./page";

const EXAMPLES: [string, string, string][] = [
  [
    "Google Gemini",
    "Has a free tier. Google may use free-tier text to improve its products, so use it with demo data only.",
    "LLM_PROVIDER=gemini\nLLM_MODEL=gemini-3.8-flash\nLLM_API_KEY=your-key",
  ],
  [
    "Ollama",
    "Free and private, on your own computer. Slow without a graphics card.",
    "LLM_PROVIDER=openai_compatible\nLLM_MODEL=the-name-from-ollama-list\nLLM_BASE_URL=http://127.0.0.1:11434/v1\nLLM_TIMEOUT_SECONDS=600\nLLM_TEMPERATURE=0\nLLM_REASONING_EFFORT=none",
  ],
  [
    "Claude",
    "Paid, with a low price per question.",
    "LLM_PROVIDER=anthropic\nLLM_MODEL=claude-haiku-5-5\nLLM_API_KEY=your-key",
  ],
];

/** Shown until an AI provider is set up. The app never makes up AI answers. */
export function AiSetup() {
  const { data } = useLlmStatus();
  if (!data || data.is_configured) return null;
  return (
    <Panel title="Set up an AI provider first">
      <p className="max-w-prose">
        QueryGuard needs an AI model to write SQL. Pick one, put its lines in the{" "}
        <code className="font-mono text-sm">.env</code> file in the project folder, and restart the
        API window.
      </p>
      <p className="mt-2 text-sm text-muted">Still missing: {data.missing_settings.join(", ")}</p>
      <div className="mt-4 space-y-2">
        {EXAMPLES.map(([name, note, lines]) => (
          <details key={name} className="rounded-md border border-line px-3 py-2">
            <summary className="cursor-pointer font-medium">{name}</summary>
            <p className="mt-2 text-sm text-muted">{note}</p>
            <pre className="mt-2 overflow-x-auto rounded-md bg-sunken p-3 font-mono text-[13px]">
              {lines}
            </pre>
          </details>
        ))}
      </div>
    </Panel>
  );
}

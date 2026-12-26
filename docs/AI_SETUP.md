# Set up the AI

QueryGuard needs an AI model to write SQL. Without one, everything else works, but you cannot ask questions. It never makes up an answer.

1. Open `.env` in the project folder with Notepad.
2. Fill in the lines for one provider below.
3. Close the API and Web windows, and run `start.cmd` again.
4. In the app, open Settings and click **Test the AI connection**.

Never commit `.env` or share your key.

## Google Gemini (free tier)

Get a key at https://aistudio.google.com. Google may use free-tier text to improve its products, so use it with the demo shop only.

```
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.8-flash
LLM_API_KEY=your-key
```

The free tier has limits per minute and per day. The benchmark makes at least 68 requests, so it may stop early. It then gives no score, because a score from half a test would mislead.

## Ollama (free, private, slow)

Run `ollama list` to see the exact name of your model. A model made for code, such as a `qwen2.5-coder`, usually writes better SQL than a vision model.

```
LLM_PROVIDER=openai_compatible
LLM_MODEL=the-exact-name-from-ollama-list
LLM_BASE_URL=http://127.0.0.1:11434/v1
LLM_TIMEOUT_SECONDS=600
LLM_TEMPERATURE=0
LLM_REASONING_EFFORT=none
```

Without a graphics card, one answer can take minutes. If the test in Settings fails, remove `LLM_REASONING_EFFORT` first, because some models refuse it.

## Claude (paid)

```
LLM_PROVIDER=anthropic
LLM_MODEL=claude-haiku-5-5
LLM_API_KEY=your-key
LLM_INPUT_PRICE=0.10
LLM_OUTPUT_PRICE=0.50
```

The two prices are USD per million tokens, checked on 25 December 2026. They are only used to estimate cost in the benchmark. Check the current price first.

## OpenAI, Groq and others

Use `openai_compatible` with their base URL, for example `https://api.groq.com/openai/v1`. The model must support JSON schema output.

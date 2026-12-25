# AI research agent

The agent is a LangGraph graph with 11 nodes. It only uses Google Gemini, through the official `google-genai` SDK. Demo workspaces use a fixed simulated provider with the same interface.

```mermaid
flowchart TD
  A[Input validation and duplicate check] -->|valid| B[Data enrichment]
  A -->|invalid| K[Notification]
  B --> C[Company research]
  C --> D[Buying signal detection]
  D --> E[Product fit analysis]
  E --> F[Lead scoring]
  F -->|low priority| K
  F -->|otherwise| G[Outreach generation]
  G --> H[Quality validation]
  H -->|warnings, first attempt| G
  H --> I{Human approval}
  I -->|approved| J[CRM update]
  I -->|rejected| K
  J --> K
```

## Which steps call the model

Company research and outreach generation call Gemini. Every other node is ordinary code, so scores and routing decisions are repeatable. Signals and product fit are read from the validated research report.

## How AI output is checked

1. Gemini must return JSON that matches a Pydantic schema. Output that does not validate is rejected.
2. A "verified fact" must name a source. If that source is not a page Gemini really retrieved, or the workspace's own data, the claim moves to "unverified claims".
3. Employee count, revenue and funding become "Unknown" unless the report has web evidence.
4. Fixed rules check outreach for numbers missing from the source data, unfilled placeholders and unsupported claims. The agent gets one more attempt, and any remaining warnings are shown to the reviewer.
5. Web pages and CRM text are passed as untrusted data. The model has no tool that can write anything.

These checks lower the risk of invented content but cannot prove that a cited page is right. That is why a person approves.

## Approval and recovery

`interrupt()` pauses the graph at human approval, and the state is stored in PostgreSQL. The wait can last days and survives restarts. Nothing goes to the CRM before approval, and no email is ever sent.

After a failure, Retry resumes from the last checkpoint. Finished nodes do not run again, so the AI calls are not paid for twice. If a worker disappears, the run is marked as failed after 20 minutes and can be retried.

## Limits and cost

- Timeout for each call, with up to 3 attempts using backoff and jitter. `Retry-After` is respected.
- Identical requests are answered from a 24-hour Redis cache.
- Tokens and estimated cost are stored for each call. `GEMINI_MONTHLY_BUDGET_USD` stops new calls when it is reached. Prices are settings, so update them if Google changes its prices.

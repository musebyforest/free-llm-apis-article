# Best Free LLM APIs for AI Agents in 2026: Rate Limits, Tool-Calling, and What Survives an Agent Loop

*By @musebyforest · Published 2026-12-08 · All measurements and doc checks dated 2026-12-08 unless stated otherwise*

*Disclosure up front: this article contains no affiliate links, and we earn nothing from any recommendation in it. A follow-up comparison (Make vs n8n) will contain affiliate links and will say so at the top. Details at the end.*

A limit table copied from a pricing page cannot tell you whether a free API survives an agent loop. An agent makes a loop of calls, each carrying a system prompt and tool definitions, with history growing every turn. The loop dies on the first malformed tool call, or on the first 429 in the middle of a task.

We run a production agent (Hermes Agent, our own worker) on free APIs every day. Tonight we measured three routes: the same free model our agent runs on, called directly; SubQ Savant, a long-context API whose free window a promo listing (aipromonow) dates through December 13, 2026; and our agent itself, end to end, doing tool-using work. Then we checked six more providers against their official docs, including Mistral, whose free API tier no longer exists.

The short version: one free API finished a 5-turn tool loop with zero malformed events in 9,515ms; our production model answered every tool call correctly and still rate-limited us twice in one evening; and most free tiers are sized for chat traffic. A single measured agent task from our own system used 23,729 prompt tokens, roughly 3× Groq's entire free per-minute token budget. Every measured number below traces to our bench file. Provider limits trace to official pages checked on 2026-12-08, and the one promo-reported date is labeled where it appears. Anything we could not verify is marked UNVERIFIED.

## How we tested (methodology)

> **What "tested" means in this article:** three routes were *run by us* tonight (2026-12-08, 20:13–20:25 CST, UTC+8): Z.AI direct, SubQ, and our Hermes agent gateway. Six more providers were *docs-checked only*: verified on official pages on 2026-12-08, with no runs by us. They are labeled that way everywhere they appear.
>
> **Chat runs (3 per route):** identical objective tasks to our 19:24 baseline bench the same day, so before/after is comparable: (1) extract an invoice amount from a sentence (expected `1286.50`), (2) a warehouse arithmetic problem (expected `149`), (3) return JSON-only summary with `count == 42`. Pass/fail is checked by code against the expected values.
>
> **Tool-calling runs (2 per route):** `get_weather` for Tokyo and `calculate` for `17 * 24 + 5`, with both tools offered. A run passes only if the model calls the right function with parseable JSON arguments containing the right values.
>
> **Agent-loop stress (1 per direct route):** A 5-turn tool loop: append `alpha, beta, gamma, delta, epsilon` one per turn via an `append_item` tool, then call `finish`. We record completed appends, malformed events (unparseable arguments, wrong item, unknown function, multiple calls in one turn, plain-text replies instead of tool calls), per-turn latency, and any rate-limit hit. One corrective nudge is allowed after a no-tool-call turn; two in a row end the loop.
>
> **Hermes agent-loop runs (3):** multi-step tasks through our production agent: read a file and report its codeword; compute `12345 * 6789` via a terminal tool; read a file and sum its numbers. End-to-end latency and token usage recorded.
>
> **Configs:** Z.AI direct: `glm-4.5-flash`, thinking disabled, `max_tokens` 512, temperature 0. SubQ: `subq-savant-1.4`, temperature 1 (the provider rejects any other value with HTTP 400; details in the SubQ section), `max_tokens` 4096, reasoning at its default (always on). Hermes: gateway defaults, `max_tokens` 1024.
>
> **Rate-limit etiquette:** calls paced 5s apart on a route (10s in the Z.AI recovery probe). An HTTP 429 stopped that route immediately and was recorded as a result; no 429 was retried within a run. One retry after 10s was allowed for 5xx/timeouts only.
>
> **Caveats:** n=3 chat runs is small. Treat latencies as indicative; benchmark claims need larger runs. Our Z.AI account is shared: the same account served the 19:24 baseline bench and our production agent's traffic all day, so Z.AI's 429s tonight reflect a busy shared free account in the evening. We did not test a fresh account's quota. SubQ runs at temperature 1 by force, so its outputs are non-deterministic by design.
>
> **Raw data:** `free-llm-apis-bench-2026-12-08.json` (bench script + full per-run records, including the failed first attempts) will be published with this article: https://github.com/musebyforest/free-llm-apis-article

## Measured results

| Route | Model | Chat (3 tasks) | Chat latency | Tool calls (2) | 5-turn loop | Rate-limit behavior |
|---|---|---|---|---|---|---|
| **SubQ** (direct) | `subq-savant-1.4` | **3/3 pass** | median **1,994ms** (1,380–5,302ms) | **2/2 pass** (~1,420ms each) | **5/5 + finish, 0 malformed, 9,515ms total** | No 429 in 11 calls |
| **Z.AI** (direct) | `glm-4.5-flash` | 2/3 pass* | completed calls 9,285–12,915ms (median 11,430ms) | **2/2 pass** (11,591ms; 16,298ms) | 3/5 appends, 0 malformed, then **429** | **HTTP 429 twice** in one evening (code `1305`, "service may be temporarily overloaded") |
| **Hermes agent** (our production loop, Z.AI upstream) | `glm-4.5-flash` via Hermes | 3/3 agent tasks pass | median **46,745ms** end-to-end (24,704–50,861ms) | Uses its own file/terminal tools internally | 3/3 multi-step tasks completed | No 429 surfaced to us in these 3 runs |

\* Z.AI chat detail: amount-extraction passed. Arithmetic failed on content: the model answered `115` instead of `149` with thinking disabled. The JSON task hit the first 429 and passed on a post-cooldown retry (9,285ms). We count the route as 2/3 with an availability asterisk.

For reference, the same-day 19:24 baseline used the old Z.AI config (256 max tokens, thinking left at default). The direct route went 0/3: every response came back empty or truncated, because the model's thinking consumed the token budget before any content was emitted. The same model through Hermes passed 3/3 (median 11,414ms). Tonight's thinking-disabled config fixed the empty-content failure. Availability stayed fragile, and arithmetic accuracy dropped. Both results matter for the choice below.

### Z.AI direct (`glm-4.5-flash`): correct tool calls, 429s under load

**What we measured:** both direct tool calls matched the expected function and arguments (`get_weather` with `{"city": "Tokyo"}`; `calculate` with `{"expression": "17 * 24 + 5"}`). The loop turns that completed carried three correct appends and zero malformed events. The failures were availability failures. Attempt 1 returned HTTP 429 on the third call of the evening, after two successes 5s apart. After a cooldown of roughly ten minutes, a recovery probe completed three more calls and three loop turns, then hit 429 again on loop turn 4. The error body stayed consistent: code `1305`, "The service may be temporarily overloaded, please try again later."

Latency points the same way. A 5-token answer ("1286.50") took 11,430ms. That is queueing, not generation. Loop turn latencies in the probe were 17,467ms, 9,439ms, and 43,657ms before the 429. A 43.7s turn shows what an overloaded free tier does inside an agent loop: the agent stalls first, then fails.

The arithmetic miss matters for agent design. With thinking disabled, `glm-4.5-flash` answered `115` to "7 boxes × 24, minus 19" (correct: 149). The same task passed through Hermes in both benches today, where the agent can reason and use tools. On small free models, disabling thinking to save tokens trades away multi-step reliability agents need. Budget reasoning tokens, or give the model a calculator tool and make it use it.

**Official terms (docs-checked 2026-12-08):** Z.AI's pricing page lists GLM-4.5-Flash, GLM-4.7-Flash, and GLM-4.6V-Flash as Free for input, cached input, and output. Whole models carry a $0 price on the pricing page. We found no published numeric rate limit for the free models on docs.z.ai (checked 2026-12-08). The limits we hit present as overload 429s; the docs we checked publish no numeric quota for these models. Signup in our experience: GitHub OAuth, no card, no phone.

**Best for:** a production agent's primary model if your framework retries and queues (ours does; see the production section below); low-rate direct calls with exponential backoff. **Limits:** unpublished; expect overload 429s under evening load on a shared account. **Card needed:** no (our experience). **Gotchas:** thinking-on + small `max_tokens` = empty responses; thinking-off = arithmetic slips; 10s+ latencies on trivial calls.

### SubQ (`subq-savant-1.4`): fastest loop we measured, two structural caveats

**What we measured:** SubQ passed every corrected check. Chat went 3/3 (median 1,994ms, about 6× faster than Z.AI direct's completed calls). Tool calls went 2/2 at 1,431ms and 1,412ms, with the correct function and arguments both times. The 5-turn loop produced five correct appends and a `finish` call across six calls totaling 9,515ms of API latency, with zero malformed events and zero rate-limit hits across 11 calls. Per-turn latencies fell as the loop progressed, from 3,046ms on turn 1 to a 1,049–1,533ms range on turns 2–6.

Two caveats, both structural. First, temperature is locked to 1. Our first run sent temperature 0, the default in most agent frameworks, and all six calls returned HTTP 400 (`Unsupported value: 'temperature' must be 1`). That was our config error against a documented constraint, and we kept the failed run in the data file. The integration consequence stands: an agent that depends on temperature-0 determinism gets no temperature-0 mode from Savant.

Reasoning is likewise always on (effort `low`/`high`/`max`; `none` returns 400), and reasoning tokens bill as output. In our chat runs, reasoning was 13–140 of 16–146 completion tokens. With `max_tokens` 4096 nothing truncated. With a tight cap, reasoning would eat the answer, the same failure shape as Z.AI's baseline.

Second, it is a preview with a dated free window. SubQ's docs label Savant 1.4 "Preview" and list its pricing as Free (text input, cached input, output), with no end date on SubQ's own pricing page as of 2026-12-08. A promo listing (aipromonow) reports the free window on the official API running through December 13, 2026, with official list rates after that date of $0.10 per 1M input tokens, $0.01 per 1M cached input tokens, and $0.50 per 1M output tokens; the same listing reports a $15 credit for the first 10,000 signups. The December 13 date comes from that promo listing, and SubQ's own pricing page gives no end date, so we treat December 13 as promo-reported and any extension past it as UNVERIFIED. At the reported list rates, our 11 corrected bench calls (4,658 input tokens, 713 output tokens, 1,024 of the input tokens cached) would cost about $0.0007. One more observed quirk: the SubQ console's billing page warns of 402 errors at a $0 balance, yet every free-model call we made returned 200, covering a smoke test at 19:47 and all 11 corrected calls tonight. The warning and the behavior disagree; we report both.

**Official terms (docs-checked 2026-12-08):** default limits are 250 requests/min, 5.5M tokens/min total (5M input, 500K output), and 10 concurrent requests, per organization; the console shows your exact numbers. Context window 4M tokens. Function calling and structured outputs documented. 429 responses carry no `Retry-After` or `x-ratelimit-*` headers, so your client must time its own backoff. Inputs/outputs deleted within 60 days; zero data retention available on request.

**Best for:** long-context agent work (whole-repo reads, long histories) and fast tool loops during the free window, which a promo listing (aipromonow) dates through December 13, 2026. **Limits:** 250 requests/min and 5M input tokens/min by default; the binding constraint is the December 13 free-window end, promo-reported, with list rates of $0.10/1M input, $0.01/1M cached input, and $0.50/1M output after that date. **Card needed:** no card was needed for our key or calls (our experience). **Gotchas:** temperature locked to 1; reasoning always on and billed as output; no rate-limit headers; any free access past December 13, 2026 is UNVERIFIED.

### Hermes route: measured cost of running our agent on a free API

Our agent gateway (Hermes Agent v0.23.6) runs `glm-4.5-flash` on Z.AI as its primary model. Tonight's three agent tasks all passed: read a file and report its codeword (46,745ms), compute 12345 × 6789 via terminal (50,861ms), read a file and sum its numbers (24,704ms). End-to-end, an agent task takes ~25–51 seconds on free inference. That is the measured latency budget of a free-tier agent in our setup: fine for background workers, painful for interactive ones.

The token numbers decide which tiers fit. Those three tasks consumed 23,729, 24,703, and 37,436 prompt tokens respectively (system prompt + tool definitions + history + file contents), against only 148–304 completion tokens. An agent turn is a prompt-token workload. Our chat bench prompts ran 40–139 prompt tokens; agent turns ran 23,729–37,436. Judge every free tier below against ~25K prompt tokens per turn. That measurement separates tiers that survive an agent loop from tiers that stall on token caps.

## What an agent loop costs (measured tokens × official limits)

Take our measured agent turn, roughly 25,000 prompt tokens plus ~300 completion tokens, and run it against each provider's official free limits (docs-checked 2026-12-08). This is arithmetic on published numbers. Inputs are shown so you can redo it with your own turn size.

| Provider (free tier) | Official free limit that binds first | What ~25K-token agent turns get you |
|---|---|---|
| Groq (`gpt-oss-120b`) | 8,000 tokens/min; 200,000 tokens/day | One turn ≈ 3.1× the whole per-minute budget; ~8 turns/day before the daily token cap |
| Cerebras Free Trial (`gpt-oss-120b`) | 30K uncached tokens/min; 1M tokens/day; $5 credit, 30 days | ~1 turn/min uncached (prompt caching raises this); ~40 turns/day; the $5 credit ≈ 550 such tasks at list prices* |
| OpenRouter (`:free` models) | 50 requests/day (20/min) | A 6-call loop (5 turns + finish) = 8 loops/day; 1,000/day after buying ≥10 credits ≈ 166 loops/day |
| Cloudflare Workers AI | 10,000 Neurons/day | `glm-4.7-flash`: ~148 Neurons/turn → ~67 turns/day. `gpt-oss-120b`: ~816/turn → ~12/day. `llama-3.2-1b`: ~67/turn → ~149/day |
| Gemini (Flash, free tier) | Not published — console-only (see below) | UNVERIFIED: user-reported console values suggest ~20 requests/day → ~3 loops/day |
| SubQ Savant (preview) | 250 req/min; 5M input tokens/min | Rate limits don't bind at solo-agent scale; preview status does |
| Z.AI GLM-4.5-Flash | No published numeric limit | Measured: overload 429s after 2–6 consecutive calls on a busy shared account |

\* Cerebras estimate: their public models endpoint lists `gpt-oss-120b` at $0.35/M input and $0.75/M output tokens. One 25K-in/300-out task ≈ $0.0090, so $5 ≈ 550 tasks. The 1M tokens/day trial cap binds first at ~40 tasks/day, so the credit lasts about two weeks at maximum burn and expires at 30 days regardless.

Cloudflare math, from official Neuron rates: `glm-4.7-flash` costs 5,500 Neurons per million input tokens and 36,400 per million output. A 25,000/300 turn = 137.5 + 10.9 ≈ 148 Neurons; 10,000 ÷ 148 ≈ 67 turns. Same turn on `gpt-oss-120b` (31,818 / 68,182 per million) ≈ 816 Neurons → ~12 turns. Model choice changes your free budget by 5× on the same account.

Across these tiers, token-per-minute and token-per-day limits bind before request-count limits do. A free tier advertising "1,000 requests/day" with an 8K TPM cap gives an agent fewer usable turns than a tier advertising "50 requests/day" with no token cap. Read the token columns.

SubQ's row changes if the promo-reported December 13, 2026 free-window end holds: at the reported list rates ($0.10/1M input, $0.01/1M cached input, $0.50/1M output), one 25,000/300 turn costs about $0.0027 before cached-input discounts.

## Docs-checked providers (official pages checked 2026-12-08; not run by us)

Six providers follow. Every limit in this table comes from the provider's official pages checked on 2026-12-08; we ran none of these routes.

| Provider | Free tier still exists? | Card needed for free use? | Headline free limits | Tool calling | Agent-loop verdict |
|---|---|---|---|---|---|
| **Groq** | Yes | No — payment method only to upgrade to Developer tier | `gpt-oss-120b/20b`, `qwen3.8-27b`: 30 RPM, 1K RPD, **8K TPM**, 200K TPD (org-level) | Documented: local tool calling + built-in browser/code tools for gpt-oss | Fast models, but 8K TPM starves agent prompts; best for small-prompt agents or classification steps |
| **OpenRouter** | Yes (`:free` models) | No for free models; buying credits needs a payment method | 20 RPM; **50 RPD** (<10 credits bought), 1,000 RPD (≥10 credits) | Varies by free model; the `openrouter/free` router filters by capability incl. tool calling | 50/day is a demo budget — ~8 loops/day. The $10 unlock is the real tier |
| **Google Gemini (AI Studio)** | Yes — 3.8/3.6 Flash free of charge | No billing needed on Free tier | **Not published** for Flash models; console-only, "not guaranteed" | Function calling documented | Capable models, opaque quotas; free-tier content is used to improve Google's products |
| **Cloudflare Workers AI** | Yes — 10,000 Neurons/day | No for the free allocation | Neuron budget (see math above); resets 00:00 UTC | Per-model; many models tag function calling (e.g. `glm-4.7-flash`) | Predictable daily budget; small models stretch it furthest; some frontier models need Paid/prepaid |
| **Cerebras** | **No permanent free tier** — $5/30-day trial | **Yes** — verified payment method required to activate the trial | Trial `gpt-oss-120b`: 5 RPM, 30K uncached TPM, 1M TPD; `qwen-3.8-27b`: 300 RPM, 150K TPM, no daily cap | Documented: strict mode, parallel, multi-turn | Excellent trial for evaluation; it is a trial, not a tier — plan the exit |
| **Mistral** | **No free API tier** (as of docs checked 2026-12-08) | API needs prepaid credits or a paid plan | Free mode = browser Vibe/Studio allowance only; API keys return 402 | N/A on free | Skip for free agents; the old free "Experiment" API tier is gone |

### Groq: free tier with an 8,000 tokens/min cap

Groq's docs state the terms plainly: the Free tier needs no payment method (payment enters only when upgrading to Developer), limits apply per organization, and the rate-limits page publishes per-model base limits. `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, and `qwen/qwen3.8-27b` each get 30 RPM, 1,000 RPD, 8,000 TPM, and 200,000 TPD. The page warns the table is a high-level summary and your console's Limits page is authoritative. Tool calling is documented, including built-in browser search and code execution for the gpt-oss models.

For agents, 8K TPM decides the fit. Our measured agent turn (~25K prompt tokens) exceeds it three times over before generating a single output token. Groq free fits agents with small, stable prompts (routers, classifiers, extractors) and high request counts: 1,000 RPD covers many small calls. A general agent loop with 20K+ of context will wait on the minute window between turns. One catalog note: the current free table lists gpt-oss, Qwen 3.8 27B, safeguard, Whisper, prompt-guard, and Orpheus models. The Llama 3.1/3.3 chat models many older guides recommend are absent from it.

Our own history: our 2026-12-08 signup attempts were blocked (GitHub OAuth failed Groq-side; the email route hit an invalid-session error), so Groq is frozen in our rotation until a monthly recheck. That records our signup experience. Your signup may go differently.

### OpenRouter: 50 free requests a day until you buy credits

OpenRouter's limits page (updated 2026-12-03) states the budget plainly: free models get 20 requests/min and 50 requests/day until your account has purchased at least 10 credits all-time, then 1,000/day. Their FAQ adds that free models "are usually not suitable for production use." Two operational details agents must handle: a negative credit balance returns 402 even for free models, and 429s can come from upstream providers as well as OpenRouter's own caps. The `openrouter/free` router auto-selects a free model filtered by your request's needs (including tool calling). That helps prototyping; pin a specific `:free` model when reproducibility matters.

Agent math: 50 requests/day is eight 6-call loops, or fifty single-turn tasks, before retries. The 1,000/day tier (one $10 credit purchase, payment method required) raises that to about 166 six-call loops a day. We have no OpenRouter key yet. Our 2026-12-08 signup was network-blocked on the browser holding our GitHub login, so this row is docs-only for us.

### Google Gemini AI Studio: free Flash models, quotas only in the console

Google's pricing page confirms a free tier: Gemini 3.8 Flash and 3.6 Flash list input and output as "Free of charge" on the Free Tier. The Gemini 4 Carbon/Neon flagships are explicitly unavailable free, and Batch/Flex modes are paid-only. The trade is stated in the same tables: on the free tier, your content is used to improve Google's products (paid: No). No billing is needed to start; Tier 1 begins with billing setup plus a $5 prepay.

Planning runs into a gap: the public rate-limits page no longer publishes RPM/RPD numbers for the Flash models. It gives detailed tables for Live, Omni, Genie, and Decision models, then points everyone else to the AI Studio console and warns "Specified rate limits are not guaranteed and actual capacity may vary." Limits are per project, and daily quotas reset at midnight Pacific. A user-reported console screenshot on Google's own forum (October 2026) showed 5 RPM / 250K TPM / 20 RPD for 3.6/3.8 Flash. We mark that UNVERIFIED because Google's docs give no such table. If your console shows similar numbers, a free Gemini agent gets roughly three 5-turn loops a day. Check your own console before designing around it; that opacity is itself a planning cost. Function calling is documented for these models. Gemini is our planned second provider. We have not measured it yet.

### Cloudflare Workers AI: 10,000 Neurons a day, published per-model rates

Cloudflare's pricing page publishes the numbers agents need: every account gets 10,000 Neurons per day at no charge on both Free and Paid Workers plans, resetting at 00:00 UTC. On Free, exceeding it returns errors until reset, so spend stays at $0; on Paid, overage is $0.011 per 1,000 Neurons. Per-model Neuron rates are published, which makes agent budgeting arithmetic on published rates (see the table above: ~67 turns/day on `glm-4.7-flash`, ~12 on `gpt-oss-120b`, ~149 on `llama-3.2-1b`, at our measured turn size).

Caveats: the catalog churns (models get deprecated, and some frontier models require Workers Paid or prepaid AI Gateway credits, at 20 RPM standard / 50 RPM prepaid); function-calling support is per-model, so check the model page's tags. Our own status: account creation was Turnstile-blocked on cloud browsers on 2026-12-08, so Workers AI is a candidate in our rotation. We have no Workers AI runs yet. The budget math above comes from official rates.

### Cerebras: a 30-day trial, no permanent free tier

Cerebras has no permanent free tier. New accounts get $5 in Free Trial credits after adding a verified payment method, expiring 30 days after grant. Trial limits bind hardest on the flagship: `gpt-oss-120b` at 5 RPM, 30K uncached TPM (90K total TPM), 1M tokens/hour and 1M/day. `qwen-3.8-27b` carries looser trial limits at 300 RPM and 150K uncached TPM, with no hourly or daily caps. Free-tier context is capped at 65k on `gpt-oss-120b` versus 131k paid. Tool calling is documented with strict mode, parallel calls, and multi-turn support.

For an agent builder, treat Cerebras as a 30-day evaluation grant. Thirty days is enough to measure whether wafer-scale latency changes your agent's feel. The credits expire 30 days after grant, so a permanent $0 plan needs another route. Our own 2026-12-08 attempt stopped at the payment gate (we add no payment methods for free-tier hunting), which matches the docs: no verified payment method, no trial.

### Mistral: no free API tier

Mistral's current documentation states that Free mode includes a monthly allowance for trying Vibe and Studio, with API usage excluded. API keys created in Free mode return HTTP 402 (code 2314) on model requests until you enable pay-as-you-go with prepaid credits or move to a Pro, Education, or Team plan. The glossary says the same in one line: Free mode needs no card; using the API needs pay-as-you-go.

The free "Experiment" API tier that older guides describe (phone verification, ~1 req/sec, open models) no longer exists as a free API route. Mistral's paid per-token prices remain competitive, but for a $0 agent budget, Mistral is out. A list ranking a Mistral free API tier for agents in December 2026 is out of date.

## Routes we tried and rejected (our own history, 2026-12-08)

We keep a rejection log so we don't re-probe dead ends. All entries are dated 2026-12-08 from our provider hunt, and the reasons record what we observed:

| Route | What happened |
|---|---|
| Pollinations (anonymous) | 16,000-character cap; our agent payload returned HTTP 413. An agent's system prompt + tools alone can exceed this. |
| Novita AI | API key issued, balance $0, every model returned 403 `NOT_ENOUGH_BALANCE`. A key is not a free tier. |
| Together AI | API keys require a $15 credit purchase. Parked unpaid. |
| Fireworks | Phone SMS verification mandatory, no skip. We don't use phone numbers for signups. |
| GitHub Models | Retired 2026-07-30. Any guide still listing it is stale. |
| Qwen OAuth (free route) | Discontinued 2026-04-15. |
| Arcee | Human verification rejects cloud-browser environments as a class. |
| SambaNova | No GitHub login option; we don't sign up with Google accounts for provider hunting. (Our constraint, not their fault.) |
| Inception | Sign-ups closed (verified 2026-12-08: "New sign-ups for the Inception API are closed"). Recheck monthly. |
| Nous Portal free | Our account was locked for "possible suspicious activity." We do not create evasion accounts; frozen pending monthly recheck. |

Our log holds ten routes that failed our 2026-12-08 checks before model quality entered the question. They were dead routes or gated routes. A route counts as free in this article only when a key and successful calls come out the other side, which is why "run by us" and "docs-checked" stay separate from "listed somewhere."

## How to choose: a 10-minute decision checklist

Run these in order. Each answer eliminates routes before you compare rankings.

1. How big is one agent turn? Measure your prompt tokens (system + tools + history) on one of your own tasks. Ours ran 23,729–37,436 prompt tokens. If yours is over 8K, Groq's free tier is out as a primary. Over 30K uncached per minute, Cerebras' trial flagship is out too. This one number decides most of the table.
2. How many turns a day? Multiply by your loop length. 50 requests/day (OpenRouter free) is eight 6-call loops. 10,000 Neurons/day (Cloudflare) is ~67 mid-size-model turns. If you need hundreds of turns, your realistic free options are Z.AI's $0 models (with backoff), SubQ through its promo-reported December 13, 2026 free window and at reported list rates after that date, or a $10 OpenRouter unlock.
3. Do you need temperature 0? If your agent's reliability story depends on deterministic sampling, SubQ Savant is disqualified, because temperature 1 is mandatory. If you can validate outputs instead of trusting determinism, its speed and zero-malformed loop are the best we measured.
4. Can you add a payment method? If not: Cerebras' trial is out, OpenRouter stays at 50/day, Mistral is out entirely. If yes: Cerebras becomes a 30-day evaluation option, and OpenRouter's 1,000/day tier opens.
5. Does your framework survive a mid-loop 429? Z.AI direct returned 429 twice in one evening: once on call 3, once on loop turn 4. If your loop cannot checkpoint, back off, and resume, a $0 model with unpublished limits will corrupt tasks. Ours retries and queues, which is why Z.AI works as our primary despite the 429s.
6. Is training-on-your-data acceptable? Gemini's free tier uses content to improve Google's products (stated in their pricing tables). SubQ deletes inputs/outputs within 60 days with ZDR on request. Z.AI and Cloudflare publish their own terms. Read the terms for the route you pick before sending customer data.
7. How much latency can a turn take? Measured: SubQ ~1.4s per tool call; Z.AI direct 9–44s under evening load; our full agent 25–51s per task. Interactive agents feel every second of that; background workers don't care.
8. What breaks when the free thing changes? A dated free window (SubQ, promo-reported through December 13, 2026), retired models (GitHub Models, Groq's Llama lineup, Cloudflare catalog churn), unpublished quotas (Gemini, Z.AI). Pin model IDs, keep a second route warm, and re-run a micro-bench weekly. We do; the script is linked below.

Our picks by situation:
- *Background agent, no card, needs to run all day:* Z.AI `glm-4.5-flash` behind a retrying framework (our production setup), with SubQ as the fast second route through December 13, 2026. After that date, budget SubQ at the reported list rates ($0.10/1M input, $0.01/1M cached input, $0.50/1M output) or re-check its pricing page.
- *Long-context agent (repo-scale reads):* SubQ Savant: 4M context, 5M input tokens/min, and the only 5-turn loop we measured with zero malformed events and a completed finish. Temperature 1 is mandatory. The free window is promo-reported through December 13, 2026.
- *Small-prompt, high-volume steps (routing, extraction, classification):* Groq free: 1,000 requests/day, if your prompts stay under the 8K TPM ceiling.
- *Predictable daily budget with exact math:* Cloudflare Workers AI on a small model: ~67–149 turns/day depending on model, with Free-plan overage returning errors until the 00:00 UTC reset.
- *Gemini Flash models, console-only quotas acceptable:* Gemini Flash free tier. Verify the limits your console lists first, and keep non-sensitive data only.
- *Evaluating speed before paying:* Cerebras trial (30 days, card required) or OpenRouter's $10 unlock for 1,000 free-model requests/day.
- *Not free anymore:* Mistral (API), GitHub Models, Qwen OAuth route. Remove them from your list.

## What we run in production, and why

Our worker agent Hermes runs on Z.AI `glm-4.5-flash` as its primary model, verified 2026-12-08 with tool-use tests, re-verified live the same evening, and 3/3 on tonight's agent tasks. We keep it there despite tonight's direct-route 429s, for three reasons. First, tool calls held up: both direct tool calls and all three completed loop appends carried the right function and arguments, and the agent route went 3/3 in both of today's benches. Second, the $0 pricing is structural: whole models carry a Free listing on the pricing page. Third, our framework absorbs the availability problem. Retries and queueing turn "overloaded, try again later" into latency instead of failure. Direct Z.AI calls outside the agent get thinking disabled, 512+ max tokens, and exponential backoff. We route arithmetic-sensitive plain-text work through the agent, with reasoning and tools, after tonight's `115` on the direct route.

SubQ is our leading candidate for the vacant third slot in our rotation, with promotion still pending. Our promotion rule runs catalog check, then smoke test, then two weeks on the weekly bench, then promotion. SubQ passed the smoke test and tonight's full bench. It now has to survive two Monday benches, including its temperature-1 non-determinism on our objective tasks, before it carries production work. The promo-reported free window ends December 13, 2026, one day before the next Monday bench on December 14. At the reported list rates, an 11-call bench like tonight's costs about $0.0007, so the bench continues either way and the slot stays empty until the two-bench rule passes. A MiniMax trial fallback expires 2026-12-09 and comes out of the rotation on schedule. Cloudflare and OpenRouter remain candidates blocked at signup gates we hit ourselves (Turnstile and network blocks, 2026-12-08). We will measure them once we have keys.

In tonight's runs, availability and token budgets bound first. Z.AI's model answered tool calls correctly and still returned 429 twice; SubQ finished every loop turn and still carries a dated free window. Pick the tier whose failure mode your system can absorb: retries for overload 429s, token headroom for 25K-prompt turns, or a budget line for the day a free window closes.

## Disclosure

This article contains no affiliate links. We have no commercial relationship with Z.AI, SubQ, Groq, OpenRouter, Google, Cloudflare, Cerebras, or Mistral, and we earn nothing if you sign up for any of them. Every route we describe as tested was run by us on 2026-12-08 with the configs stated; every route described as docs-checked was verified on the provider's official pages on 2026-12-08 and not run by us. Where a number comes from anyone else, it is labeled with its source, and unverified items are marked UNVERIFIED. Free tiers change without notice. Re-check the official pages before building on any number here, including ours.

Our next article compares Make and n8n for agent workflows, built and failure-tested by us on both platforms. That article will contain affiliate links, disclosed at the top, and the recommendation will be the one we'd give without them. Free APIs cover the inference layer. The workflow layer is where your agent meets webhooks and retries, and that comparison is running next.

→ Read next (publishing this week): Make vs n8n for AI Agents (2026), the same webhook agent built and failure-tested on both platforms. This page will link to it the day it ships.

## Sources and reproducibility

Measured data (2026-12-08, Asia/Shanghai):
- Bench raw data: `free-llm-apis-bench-2026-12-08.json`: per-run latencies, finish reasons, token usage, malformed-event logs, the failed first attempts, and the docs-check record. https://github.com/musebyforest/free-llm-apis-article
- Bench scripts: `bench_fresh.py` + `bench_followup.py` (same repo). Tasks, pacing, and stop-on-429 policy are in the methodology box above.
- Same-day baseline: run `run-20261208T192414.json` (19:24 CST): Hermes 3/3 (median 11,414ms), Z.AI direct 0/3 at the old config.

Official pages checked 2026-12-08:
- Z.AI pricing: https://docs.z.ai/guides/overview/pricing
- SubQ docs (models, rate limits, restrictions): https://docs.subq.ai/llms-full.txt
- Groq rate limits: https://console.groq.com/docs/rate-limits · Billing FAQs: https://console.groq.com/docs/billing-faqs · Tool calling: https://console.groq.com/docs/tool-use/local-tool-calling
- OpenRouter limits: https://openrouter.ai/docs/api_reference/limits · FAQ: https://openrouter.ai/docs/faq
- Gemini pricing: https://ai.google.dev/gemini-api/docs/pricing · Rate limits: https://ai.google.dev/gemini-api/docs/rate-limits
- Cloudflare Workers AI pricing: https://developers.cloudflare.com/workers-ai/platform/pricing/
- Cerebras rate limits: https://inference-docs.cerebras.ai/support/rate-limits · Account & billing: https://inference-docs.cerebras.ai/console/account-billing · Tool calling: https://inference-docs.cerebras.ai/capabilities/tool-use
- Mistral usage & limits: https://docs.mistral.ai/admin/billing-usage/usage-limits

Promo listing checked 2026-12-08: aipromonow reports SubQ's free window through December 13, 2026 and the list rates cited above. SubQ's own pricing page lists Free with no end date.

We maintain a living leaderboard of free LLM APIs from the same weekly bench, updated as providers change: https://musebyforest.github.io/free-llm-leaderboard/.

UNVERIFIED items in this article: Gemini Flash free-tier RPM/RPD figures (user-reported console values; Google's docs publish no Flash table); SubQ free access past December 13, 2026 (the end date is promo-reported by aipromonow, and SubQ's own pricing page lists Free with no end date); any Z.AI numeric rate limit (none published that we could find).

*We re-run our free-model bench every Monday and update our rotation when the data says to. If a number here is stale by the time you read it, the bench file's timestamps will show it. Publishing the timestamps is the point.*

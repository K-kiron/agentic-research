# Run a study with a chat model

The optional `ChatDriver` uses the Python standard library. It makes a single
non-streaming request for each delegated role, starting with a fresh message list.
Your endpoint must accept Chat Completions requests with `response_format` set to
`{"type":"json_object"}`. The model must follow the [JSON protocol](protocol.md)
and produce Python source for the experiment roles. API compatibility alone
cannot guarantee a usable research design.

For question generation and literature review, the driver supplies indexed
excerpts. A model can cite an excerpt by ID. The driver expands it to the
literal source text before the study checks the quotation. An ID from the
wrong source fails validation. A matching quote does not guarantee relevance.

## Local smoke test

Start a compatible server, such as an Ollama instance with a suitable model
already installed. From the repository checkout, substitute its model ID for
`MODEL_ID` and choose a new output directory. The example uses the bundled
synthetic source notes so you can inspect the workflow without sending private
research material.

```console
agentic-research research --brief src/agentic_research/fixtures/study-brief.json --directory ../model-plan --model MODEL_ID --base-url http://127.0.0.1:11434/v1
```

Even a planning run sends inputs to the selected model. Inspect the plan and
the generated Python programs. Only enable execution for trusted programs in
an isolated environment with restricted credentials, files and network access.
The evaluator and candidate run locally with the privileges of the process.
The model can legitimately decline to proceed when the sources are insufficient.

For a real study, supply your [own dated brief](research-workflow.md) or
[collect a small corpus](retrieval.md). Use a model with enough context for
the complete sources, earlier responses and planned programs.

## Endpoint and credential handling

Pass the API root including the version path. The driver appends
`/chat/completions`. It requires HTTPS except for HTTP on `localhost`,
`127.0.0.1` and `[::1]`. It connects directly by default and refuses redirects.
Pass `--use-env-proxy` to honor an HTTP CONNECT proxy from `HTTPS_PROXY`
for HTTPS endpoints, subject to `NO_PROXY`. Proxy URLs containing credentials
are rejected. Only use a trusted network and proxy.

Use `--max-output-tokens 4096` to send a per-request `max_completion_tokens`
limit to endpoints that support it. Each CLI result's `usage` counts attempted
requests and sums prompt and completion tokens reported by all chat drivers in
that invocation. Compare `reported_requests` with `requests` before estimating
cost. Resuming starts a new count. These limits do not cap currency charges.

- For `https://api.openai.com/v1`, the default environment variable is
  `OPENAI_API_KEY`. The driver reads it at request time.
- A custom or local endpoint receives no bearer token by default. To enable
  authentication, set a dedicated environment variable through your secret
  manager and pass its **name** with `--api-key-env RESEARCH_MODEL_KEY`.
  The default provider's variable name is reserved for its own endpoint.
- Keep keys out of arguments, prompts, sources and URLs. A hosted model may
  receive source text, generated code, prior decisions and final measurements.
  Check your permissions before sharing them. Model calls can incur charges.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| HTTP 401 or 403 | Check the endpoint and its credential variable. |
| HTTP 404 | Verify the API root, including any version prefix, and the model ID. |
| HTTP 400 or 422 | Check JSON mode and context length. Try a smaller source corpus. |
| Request failed or timed out | Check connectivity, TLS trust and server latency. The timeout applies to socket operations. |
| Invalid model response | Inspect stage errors. An incomplete response, refusal, code fence, duplicate key or nonfinite number fails validation. |

No automatic retries are made. Each HTTP response is capped at 4 MiB.
The driver discards raw HTTP error bodies. The harness still records the
requests and decoded role results, so keep run directories private.
The binding fingerprints the model ID, URL, credential variable name,
timeout, proxy flag, token limit and adapter version. Model weights and provider behavior can change.
Offline tests use a simulated transport and verify the workflow plumbing.

## Design timeouts

For chat designs the adapter supplies a 10-second timeout per evaluator when
the model omits `task.timeout_seconds`. An explicit timeout still has to pass
the contract and workload limit. The adapter never retries a blocked Study
automatically. Inspect generated code before allowing any execution.

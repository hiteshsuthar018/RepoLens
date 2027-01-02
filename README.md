# RepoLens

**Source evidence, not guesses.** A read-only codebase Q&A utility built as an original AI-assisted portfolio project. Search source code using plain questions and receive line-numbered quotations, with server-side verification independent of the language model. Starts with a synthetic parcel-pricing repository, so a reviewer can run it without any keys, external services, or proprietary code.

## Quick start (Linux / macOS)

Python 3.11+.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e '.[test]'
uvicorn repolens.api:create_app --factory --host 127.0.0.1 --port 8000
```

Visit http://127.0.0.1:8000 for the responsive evidence explorer or http://127.0.0.1:8000/docs for OpenAPI.

```bash
curl -s http://127.0.0.1:8000/api/ask \
  -H "Content-Type: application/json" \
  -d '{"question":"Where are maximum retries configured?"}'
```

The response includes status, exact quoted source, relative paths, 1-based line numbers, the source SHA-256 and a request ID. Try "How is express delivery fee calculated?" or "What is the database encryption algorithm?" The latter should refuse for insufficient evidence.

For a local, **non-sensitive** repository you explicitly control, set `REPOLENS_ROOT=/absolute/path/to/a/specific/repository` before launching. It is read once at startup; clients cannot change the root. Restart after edits to make a fresh snapshot. Do not point at your home directory, private employer/client code, or secrets. Keep the API on loopback: the MVP has no authentication or multi-user isolation.

## Architecture

```mermaid
flowchart LR
  A[Browser or REST client] --> B[FastAPI]
  B --> C[Lexical evidence retrieval]
  C --> D[Immutable bounded source snapshot]
  C --> E[Independent citation validator]
  D --> E
  E --> F[Exact evidence or abstention]
  G[Optional Strands CLI] --> H[MCP stdio server]
  H --> D
  G --> E
```

- **FastAPI** serves a small REST API and accessible HTML/CSS/JS explorer.
- **Python retrieval** splits identifiers into lexical terms, ranks short source spans, and declines queries with weak coverage. The immutable snapshot precomputes lexical features; directory names alone cannot satisfy evidence coverage, and filename matches only break ties between source-backed spans. It is deterministic, not semantic search.
- **Citation validator** independently reconstructs exact source lines and compares their hash and quote. The offline and optional model paths use the same validator. The model may select from the deterministic top-five candidate spans; it cannot add free-form answers or invented references.
- **Read-only MCP tools** expose only bounded search and read of approved source data. Files are opened with anchored directory descriptors and no-follow flags on Linux/macOS. Symlinks, hidden paths, common credential filenames, oversized files and some recognizable secrets are filtered. Source snapshots are bounded to 250 files, 2 MiB, 64 KiB per file and 500 traversed directories.
- **HTTP input boundary** rejects POST bodies over 8 KiB before JSON parsing (declared length and actual streamed bytes), malformed lengths with HTTP 400, and schema-invalid questions with HTTP 422. Questions must be 2–500 characters after trimming; unknown fields are rejected.
- **Observability** logs request ID, evidence count, status and latency; not questions or source text.

## Optional agentic mode (Strands + MCP)

This opt-in CLI uses official Strands and MCP Python SDK APIs. The cloud path is intentionally **restricted to the synthetic demo**. It requires permission to invoke an AWS Bedrock model and may incur model-provider fees. No model call is made in offline mode. Do not put private information in cloud-mode questions. Invocation limits bound turns and tokens (soft ceilings). The optional dependencies are version-family constrained; validate provider compatibility in your own environment. Do not add credentials to this repository.

```bash
pip install -e '.[agent]'
export REPOLENS_BEDROCK_MODEL_ID="<authorized model identifier>"
python -m repolens.agent_cli --allow-cloud-model "Where are maximum retries configured?"
```

The CLI starts the local MCP server on stdio, exposes `search_source` and `read_source`, prompts Strands to select exact retrieved spans, and independently validates the JSON returned. Cloud inference is not needed to run or test the demo's REST API.

The MCP endpoint can also be run independently via `python -m repolens.mcp_server` (stdio, not an HTTP server). SDK references: [Strands MCP tools](https://strandsagents.com/docs/user-guide/sdk/tools/mcp-tools/) and [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk).

## Test

```bash
python -m unittest discover -s tests -v
```

Tests cover supported answers, insufficient evidence, tampered quotes, unrelated spans, traversal and symlink rejection, size/sensitive-name filters, immutable snapshot behavior, API response shape and source access. The synthetic retrieval regression suite checks 10 supported questions for expected exact evidence in the top three, five unsupported questions for abstention, misleading directory names, and deterministic concurrent search. These are curated regressions, not a claim of accuracy on arbitrary repositories. The optional MCP test also verifies a real stdio list/search/read round trip and denied traversal; it is skipped when the MCP SDK is absent.

Validation: eighteen tests passed with Python 3.12, FastAPI 0.141.1, Pydantic 2.13.4 and MCP 1.29.0. A live loopback Uvicorn server returned HTTP 200 for the UI, health endpoint and verified retry evidence. The optional Strands cloud model call and container build were not executed; no model credentials or spend were used.

Container build (optional):

```bash
docker build -t repolens .
docker run --rm -p 127.0.0.1:8000:8000 repolens
```

## Limitations and roadmap

This is an MVP, not a production security boundary or a semantic fact checker. Exact quotations establish provenance, not that a claim is true. Secret filtering is defense in depth, not exhaustive. Only use curated non-sensitive source; a hostile local writer can still affect an untrusted filesystem. No cloud model invocation is assumed or billed. API authentication, configurable search quality, stronger retrieval evaluation, request rate/time limits and a richer UI are natural next increments. The existing GitHub Actions workflow runs offline tests on pushes and pull requests.

The synthetic ParcelPost examples have no external business data. Source was developed with AI assistance; no employer project or code was copied. Review and understand the implementation before presenting it as part of a portfolio.

### Inspect and reuse evidence in the browser

Search for a source excerpt, then select **Inspect surrounding source**. The UI reads the bounded span from the same immutable snapshot and checks the file hash, path, line range, and exact quoted lines before showing the surrounding code with evidence highlighted. A mismatch is reported instead of displayed as verified. **Copy citation** includes the exact path, line range, snapshot SHA-256, and quote (with a selectable manual fallback when clipboard access is unavailable). Verification establishes snapshot identity, not semantic correctness. No remote requests are made by the UI.

For a DOM-only smoke test using the actual HTTP API without a browser binary, start the app on port 8765, install `jsdom` locally and run `node tests/ui_dom_smoke.cjs`. It exercises exact context verification, copy fallback, mismatch rejection, abstention, and local-only network requests. This is a DOM test, not a visual browser/layout test.

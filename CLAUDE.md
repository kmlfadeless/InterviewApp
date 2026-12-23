# AI Interview contributor guide

AI Interview is an educational, anonymous Streamlit interview practice app. Keep the existing deterministic workflow and direct OpenRouter calls. Keep the project small and easy to explain. Avoid agents, orchestration frameworks, new network services and new persistence unless explicitly requested.

## Working agreement

- Read the current task, this file and applicable nested instructions. For UI work read `interview/views/CLAUDE.md`. Follow explicit current user requirements over old repository conventions. Preserve unrelated work. Never use a destructive reset.
- Work locally by default. Push, merge, publish, tag, change remote settings, deploy or use live providers only with explicit authorization. A push to main can deploy. Keep the VPS and Community Cloud branches separate. Never merge main wholesale into streamlit-cloud. The latter has its own storage, models, hosting and privacy text. Port shared changes only when requested.
- Never inspect real secret values, include them in logs, examples, fixtures or commits, or use real CVs for tests. Keep local .env and Streamlit secrets ignored. Use synthetic data, injected fakes and controlled environment variables.
- Keep changes cohesive. Fix defects with regression tests. Prefer typed, small functions, explicit state and composition. Avoid speculative abstractions, dynamic service discovery and unrelated churn. Keep documentation consistent with checked-in behavior. Distinguish intended infrastructure settings from verified deployment facts.

## Local development and checks

Use uv and the committed lockfile. Install with `uv sync --locked`. Add dependencies via `uv add` or `uv add --dev` only when justified. Review lockfile changes. Use `uv run --frozen streamlit run app.py` for local work with safe configuration. Docker Compose alternatives are listed by `make help`.

This branch targets Python 3.15 only: `.python-version`, `requires-python = ">=3.15"`, Ruff `target-version = "py315"`, the Docker images, the devcontainer and CI must agree. Use modern syntax (`X | None`, built-in generics, `collections.abc`, `StrEnum`, `datetime.UTC`, `zip(..., strict=True)`). The streamlit-cloud branch stays on Python 3.12 with its own floor; when porting a change there, adapt it instead of copying 3.15-only syntax or APIs.

Run the applicable checks and report exact outcomes, skips and blockers.

- `uv run --frozen ruff check .`
- `uv run --frozen ruff format --check .`
- `uv run --frozen pytest -q`
- `uv run --frozen pre-commit run --all-files` in a safe worktree. Hooks may rewrite files. Review their diff.
- `make check` for the Docker equivalent of lint, formatting and tests. Verify image startup and health when packaging changes. Never load production settings for local checks.
- `gitleaks git --redact --log-opts="--all" .` or `make secrets` for the full-history secret scan that CI runs.

Use tests/conftest.py fakes and a plain mapping for InterviewController. Test UI with Streamlit AppTest and a mocked OpenRouterConnector.complete. Match the actual service's JSON schema, including the category-keyed question object. Re-fetch widget handles after reruns. For upload simulation see tests/test_app.py. Keep network and paid calls out of automated tests. Use deterministic clocks and synchronization for concurrent cases.

## Boundaries and behavior

- app.py wires Streamlit, visitor identity, the shared usage store, controller, legal pages and stage views. Views own widgets and callbacks. Keep Streamlit out of controllers, services and models. The controller coordinates a mapping-backed AppState. Services implement focused operations. Models own domain rules. Views may consume model types. Keep lower layers independent of higher ones.
- Keep prompts in prompts/*.md and render in the chosen language. Keep data separate from instructions. Treat CV text, posting content, submitted answers and model output as untrusted. Validate and bound structured output. Use shared parsing helpers where appropriate. Escape model text for the rendering context. Avoid displaying internal errors or logging user content.
- UI strings belong in locales/{de,en,uk,ru}.json with identical keys and placeholders. Use controller.t and localized Message values. Preserve the white-blue-white flag for Russian. Language and model selection belong to the start screen. Language changes refresh dependent analysis. Preserve settings/model on restart and distinguish restart from clearing all user data.
- Support manual title/description, general interviews, approved job imports, optional CV analysis, matching and demo CV. Match against the detected posting or typed target. Preserve approximate-match disclosure for title alone. Avoid repeating a failed match on every rerun. Ignore outdated results.
- Real CV upload requires explicit consent, enforced by the controller (`submit_cv`/`analyze_cv`), not only by the disabled uploader. Revocation clears upload, profile, match and stale results. Demo CV remains usable without real-upload consent. Keep Streamlit and local PDF size limits in sync. Clear session and widget data without clearing spending counters.
- Code reviews are a subset of hard questions. Clamp counts, count CV questions only with a profile, disable zero-total starts. Answer length controls expected effort. Preserve category order, bounded retry for short generation, snippets and hidden evaluation references. Score choice questions locally including partial credit. Keep free-text evaluation bounded and parallel within the budget: `evaluate_all` queues a request refused by `reserve()` (never sent) again only while another evaluation is running or has settled since it started, reduces concurrency to what is in flight, and makes the refusal final otherwise or after `MAX_DEFERRALS`/`MAX_WAIT`, raising `EvaluationRefusedError` with the evaluations made (the controller keeps them). A resumed answer keeps its remaining attempts; never swallow budget refusals as failed evaluations or wait with nothing in flight. Exclude failed evaluations from both score and maximum. Preserve successful results during retry. Summary failure must leave scores available. Export PDF locally with bundled fonts and plain text.
- Preserve rerun semantics tested in tests/test_reruns.py. Join identical in-flight steps, allow a different step in the same session to proceed and keep cross-session visitor locking. Preserve ownership-safe release, pending flags, stale-result checks and plain state references needed after Streamlit replaces a run. Keep I/O out of widget callbacks where the existing loading stage handles it.

## External requests and spending

- Centralize model calls in OpenRouterConnector.complete. Bind selected model and visitor guard to every production service. Keep explicit output bounds, provider price restrictions, ZDR and data-collection restrictions, concurrency limits, timeouts and disabled SDK retries. Never silently relax privacy or change models/prices. Verify provider facts separately before authorized changes.
- Reserve against visitor and global USD budgets atomically before a request. Settle against the original reservation: `reserve()` returns a `Reservation` with the day-keyed counter keys, and `settle()` adjusts exactly those, both in one store transaction (`adjust`), never below zero. Treat uncertain outcomes conservatively. A token estimate is not a guaranteed upper bound: only the output part (`max_tokens` at `max_price`) is a true maximum; describe the prompt part as an estimate. Always propagate UsageLimitError to the controller and preserve access-code limits and targeted retries. Never silently fall back to memory on configured database failure. Memory mode is process-local and resets on restart.
- Store only necessary pseudonymous accounting data with expiry. Use a daily salted HMAC of visitor identity and a shared unknown bucket if unavailable. Trust an IP header only behind a trusted proxy that overwrites it. Never trust arbitrary forwarded headers. Keep secrets such as ACCESS_CODE, USAGE_HASH_SALT, USAGE_DB_PASSWORD and OPENROUTER_API_KEY outside source control.
- Preserve JobUrl and WebPageFetcher allowlists for individual Greenhouse, Lever and Ashby postings. Rebuild URLs from validated IDs. Retain public-address checks, pinned connections, TLS hostname verification, restricted redirects, disabled environment proxies, size/time caps and fetch throttling. Never fall back to arbitrary fetching. Review platform permissions before expanding support.

## Secrets, documents and publication

- Gitleaks 8.30.1 is a permanent check: the `gitleaks-system` pre-commit hook scans staged changes and `.github/workflows/secret-scan.yml` scans the full history of all refs on every push and pull request. Keep the versions pinned in step (hook rev, workflow checksum, compose image digest, docs). Always use `--redact`. Never print, log or commit secret values or scan reports. Add no allowlist or `.gitleaks.toml` exception without a justification comment, and never suppress a genuine finding. A leaked credential must be rotated; a history rewrite does not revoke it. Only the owner rotates credentials.
- Configuration lives in `.env` (ignored) or deployment secrets. `.env.example` holds placeholders only. Keep the secret-scan workflow free of secrets, write permissions and deployment steps.
- User-provided documents (CVs, postings, answers) are processed in memory only. Never commit, log, cache to disk or use real ones in tests. Only the fictional demo CV is a tracked PDF.
- Commit only original work and third-party material whose license allows redistribution, with its notice. Never add course or assignment texts, screenshots, externally hosted course assets or other proprietary material. Keep the repository understandable without any external learning platform.
- Before publishing, check that both branch histories pass Gitleaks, that no proprietary material or private data is reachable and that IDE and local files stay untracked. Publishing, history rewrites of remote branches and force-pushes need explicit owner approval.
- Renovate (`renovate.json`, read from main for both branches, `useBaseBranchConfig: merge`) proposes updates; never enable automerge. Keep grouped versions in step (uv in Dockerfile, compose and deploy workflow; Gitleaks in hook, workflow checksum and compose digest). Python minor upgrades need dashboard approval and a coordinated change. After any dependency change run `uv lock --check` and the full checks.
- `main` (VPS) and `streamlit-cloud` (Community Cloud) are independent deployments with their own Python version, dependencies, storage, models, configuration, privacy text and analytics. Never merge or synchronize them; port a shared change only on request and adapt it to the branch.

## Publication and privacy

Preserve the AI notice, footer, external Impressum link, clear-data control, German and English privacy and terms pages, noindex metadata and container noindex handling. Keep legal pages independent of AI. Do not copy the postal address or add a robots.txt block that hides noindex. Check actual deployment data flows including server-side Matomo before changing privacy statements. Flag unverified claims for owner review. Preserve third-party notices and DejaVu licensing.

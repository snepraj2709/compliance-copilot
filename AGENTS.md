# Agent instructions

These instructions apply to the entire repository.

## Current project mode: V0

The project is currently building the V0 assignment described in [assignment-implementation.md](assignment-implementation.md).

Before changing code, configuration, database schemas, infrastructure, tests, or project documentation:

1. Read `assignment-implementation.md` in full. It is the source of truth for the current scope, stack, database design, API, build order, tests, evaluation, and acceptance checklist.
2. Read [docs/preference.md](docs/preference.md) in full. Follow its rules for minimal code, project structure, reuse, and writing style.
3. Inspect the current code and tests. The assignment describes required behavior, but it does not prove that behavior has already been implemented.

Reopen these files at the start of every implementation task. Do not work from memory or an older summary.

## V1 and V2 are inactive

[docs/Detailed-Implementation.md](docs/Detailed-Implementation.md) is inactive. Ignore it until Sneha explicitly asks to build V1 or V2.

[docs/technical-architecture.md](docs/technical-architecture.md) records future architecture context. It does not control V0 and must not override `assignment-implementation.md`.

Do not use future plans to add complexity to V0 or to reject a simpler V0 requirement. Do not implement V1 or V2 features until Sneha explicitly asks to start that version. If a request is unclear, continue within V0 or ask before crossing the boundary.

When Sneha starts V1 or V2, read both future documents in full before making changes and follow the version she names.

## Source of truth for V0

- The current user request defines the immediate task boundary.
- `assignment-implementation.md` controls all V0 implementation decisions and acceptance requirements.
- `docs/preference.md` controls code structure and writing style where it does not conflict with the assignment.

If a request conflicts with the assignment or adds something listed as out of scope, stop and explain the conflict. Do not invent extra services, endpoints, providers, abstractions, or product features.

## Implementation rules

- Build the smallest complete solution that meets the V0 assignment.
- Follow the numbered implementation order in `assignment-implementation.md`.
- Finish the required browser-to-database flow before optional work.
- Use only the V0 stack and dependencies named in the assignment. Ask before adding anything else.
- Keep feature code in its owning module. Put code in `common` only when more than one module uses it.
- Reuse existing code when it already handles the requirement. Avoid abstractions for hypothetical future needs.
- Keep API, database, frontend, and evaluation contracts consistent when one of them changes.
- Use migrations for database changes. Do not edit a migration that has already been applied.
- Treat `policy_corpus/` as source material. Only ingest files listed in `policy_corpus/assignment-files.txt`. Do not edit, rename, replace, or delete PDFs unless the user asks.
- Keep every item under `Explicitly out of scope` out of V0.

## Repository safety

- Check `git status` before editing. Preserve unrelated staged, unstaged, and untracked work.
- Never discard, overwrite, stage, commit, push, deploy, or delete unrelated work.
- Do not commit, push, deploy, delete data, or make external changes unless the user explicitly asks.
- Use `.env.example` to document configuration. Never print, copy, modify, or commit secrets from `.env`.
- Mock OpenAI calls in automated tests. Do not make paid calls without explicit approval.

## Verification

- Add or update focused tests for changed behavior.
- Run the checks required by the relevant assignment step and the V0 acceptance checklist.
- Run applicable formatting, linting, type, migration, and Docker checks when the project provides them.
- Run `git diff --check` before finishing.
- Do not weaken tests, validation, citation checks, retrieval thresholds, or abstention behavior to make a check pass.
- Do not claim the V0 core is complete until every acceptance item in `assignment-implementation.md` passes.
- If a check cannot run, state why and leave the affected item incomplete.

## Documentation and handoff

- Keep documentation short, direct, and free of unnecessary jargon.
- Use the humanizer skill for user-facing text and Markdown, as required by `docs/preference.md`.
- Document only behavior that works. Clearly label limitations and unfinished work.
- Keep setup commands, environment-variable names, selected corpus files, evaluation results, and known limitations accurate in `README.md`.
- End each task with the files changed, checks run, results, and any remaining blocker.

---
name: progressive-pr-review
description: Perform complete, repository-aware pull-request reviews in resumable behavioral slices. Use when Codex is asked to review, continue reviewing, approve, or request changes on a GitHub PR and the review should survive new commits or multiple turns, inspect specification and existing-review context, avoid duplicate findings, and pause after one coherent slice.
---

# Progressive PR review

Review one behavioral slice per turn and persist enough state to resume safely. Review production code; treat tests as evidence. Never run the reviewed repository's local tests, linters, type checks, builds, or other checks.

Read [references/review-rubric.md](references/review-rubric.md) completely before planning slices or reviewing code. Use [scripts/review_state.py](scripts/review_state.py) for all persisted state. Resolve both paths relative to this SKILL.md; command examples below assume the skill directory is the working directory. The script's default state root is `~/.codex/state/progressive-pr-review/`; pass `--state-root` only for testing or an explicitly requested alternate location.

## Operating rules

- Keep the review read-only unless the user explicitly selects reply command 2 for a finding. That selection authorizes only the selected PR comment.
- Fetch remote PR data with the available GitHub connector or `gh`. When using `gh`, confirm authentication and use network escalation if the environment requires it.
- Do not check out, merge, rebase, or modify the PR branch.
- Report only defects introduced or materially worsened by the PR. Do not report pre-existing baseline problems.
- Inspect existing reviews, comments, and unresolved threads before reporting. Suppress duplicates even if wording differs.
- Use current-head code and current-head line anchors. A patch line from stale PR metadata is not sufficient.
- Preserve dismissals unless materially changed code supplies new evidence for the same concern.
- Do not let CI status or GitHub review state decide the code verdict.

## 1. Resolve and capture the PR

Accept a GitHub URL, `owner/repo#number`, PR number in the current repository, or the current branch. Resolve a canonical `owner/repo`, PR number, base ref/SHA, head ref/SHA, and URL. If resolution is genuinely ambiguous, ask one concise question.

Fetch a complete snapshot at the latest remote head:

- title, body, author, draft state, labels, base, head, merge base, and head SHA;
- commit list and commit messages;
- complete changed-file list, patches or base-to-head diffs, and current-head file contents needed for review;
- submitted reviews, top-level discussion, inline comments, and unresolved review threads including resolution/outdated state;
- linked issues plus linked PRDs, implementation documents, design documents, and acceptance criteria;
- current CI/check results and GitHub review/merge state, for separate reporting only.

Follow pagination. Do not assume a default page contains all files, commits, comments, or threads. Prefer thread-aware GraphQL data for unresolved inline discussions. Record every context source:

```bash
python3 scripts/review_state.py init --repo OWNER/REPO --pr NUMBER --head HEAD_SHA --base BASE_SHA
python3 scripts/review_state.py set-context --repo OWNER/REPO --pr NUMBER --kind pr --locator PR_URL --status loaded
```

When raw artifacts are supplied, verify their repository, PR, and head identity, record them as context sources, and use them without refetching only if they are complete and current.

## 2. Discover instructions and specification

Read applicable instruction files from repository root down to every changed production file. Read only relevant standards, contribution guides, and architecture documents, but read selected files completely. Follow repository-specific instructions over this generic rubric.

Trace issue and document links from the PR body, commit messages, linked issues, repository docs, and branch naming. Fetch authoritative external context when access is available. Record each source and whether it loaded, was missing, or was inaccessible.

If authoritative product or design context cannot be found, ask once for it. If the user provides none or does not know of any, continue and state that specification coverage is limited to the PR description, linked issues, tests, and observable repository contracts. Do not ask again on resume.

## 3. Plan stable behavioral slices

Exclude generated files, vendored code, lockfiles, snapshots, pure formatting changes, and tests from primary review targets. Still inspect them when they establish intent or expected behavior.

Group production files by end-to-end behavior, execution flow, and dependency boundary. A slice normally contains 5-15 production files or one coherent behavior. Prefer caller-to-storage or input-to-output paths over directory batches. Put shared foundations before dependent flows. Assign stable IDs such as `S01-auth-token-flow`; IDs and file membership should remain stable unless new commits change behavior boundaries.

Save the plan using a JSON array whose objects contain `id`, `title`, `behavior`, `files`, and `depends_on`:

```bash
python3 scripts/review_state.py set-slices --repo OWNER/REPO --pr NUMBER --file /tmp/pr-slices.json
```

If the PR has no reviewable production change, skip to the final recheck and explain why.

## 4. Recheck the head before every slice

Fetch the remote PR head immediately before review. If it changed, fetch the new commits and changed paths since the recorded head, then run:

```bash
python3 scripts/review_state.py set-head --repo OWNER/REPO --pr NUMBER --head NEW_SHA --changed-file path/one --changed-file path/two
```

The script returns affected slices to re-review. Rebuild only slices whose behavior or membership changed. Re-review previously reviewed files touched by new commits; do not restart unaffected slices. Refresh current-head file content and line numbers.

Revalidate active findings attached to changed files. When current-head code no longer supports one, record the resolution instead of dismissing it:

```bash
python3 scripts/review_state.py resolve-finding --repo OWNER/REPO --pr NUMBER --fingerprint FINGERPRINT
```

Mark the chosen slice `in_progress`. Review no more than one slice in the turn.

## 5. Run three isolated passes

Run these passes independently so one pass's conclusions do not prime another:

1. Correctness and specification compliance.
2. Clarity, naming, and repository standards.
3. Simplification, reuse, query efficiency, and unnecessary complexity.

When subagents are available, run three parallel reviewers. Give each reviewer only the PR/base/head identity, the slice's production code and relevant diff, necessary callers/dependencies, tests as evidence, applicable instructions, specification sources, and its assigned rubric section. Do not include other reviewers' findings. When subagents are unavailable, use separate sequential passes and clear the candidate list between passes.

Apply the attribution, severity, and evidence rules from the rubric. Validate every candidate against the base and current head. Search existing discussions and stored findings before accepting it. Generate or record findings with stable fields:

```bash
python3 scripts/review_state.py add-finding --repo OWNER/REPO --pr NUMBER --slice S01-auth-token-flow --severity should-fix --rule correctness --file src/auth.ts --line 42 --symbol verifyToken --summary "Expired tokens are accepted after cache hits"
```

If `suppressed` or `duplicate` is true, do not present the finding unless materially changed code provides new evidence. In that case pass `--materially-changed` and explain the new evidence.

## 6. Present one slice

Present all accepted findings from all three passes together, ordered by severity and execution flow. Use exactly these categories:

- `Blocker`
- `Should fix`
- `Optional simplification`

For each finding include evidence, user or system impact, a current-head `path:line`, and a concrete solution. Do not invent a finding to populate a category. If there are none, say the slice has no findings.

Then mark the slice reviewed at the current head and stop:

```bash
python3 scripts/review_state.py set-slice-status --repo OWNER/REPO --pr NUMBER --slice SLICE_ID --status reviewed
```

End with these numbered reply commands exactly:

1. Explain diagrammatically
2. Post a PR comment
3. Dismiss
4. Review next slice

When more than one finding exists, tell the user to include finding numbers with commands 1-3. Do not proceed to another slice in the same turn.

## Reply commands

For command 1, explain only the selected finding with a compact Mermaid flowchart followed by plain language. Show the current behavior, failure point, and proposed behavior.

For command 2, post immediately. Inline-comment on the current-head diff when GitHub accepts the anchor; otherwise post a concise top-level comment with `path:line`. Before writing, load and apply the `humanizer` skill when available. Preserve the technical claim, evidence, impact, and suggestion. Do not submit an approval/request-changes review or resolve a thread. Record a successful comment:

```bash
python3 scripts/review_state.py record-comment --repo OWNER/REPO --pr NUMBER --fingerprint FINGERPRINT --comment-id ID --url URL
```

For command 3, persist each selected dismissal. Ask for no justification unless the selected finding is ambiguous:

```bash
python3 scripts/review_state.py dismiss --repo OWNER/REPO --pr NUMBER --fingerprint FINGERPRINT
```

For command 4, start the next pending or invalidated slice on the next turn by repeating the head recheck.

## 7. Finish the review

After the last slice, fetch the latest head one final time. If it changed, invalidate affected slices and continue reviewing them before a verdict. Reinspect unresolved accepted findings and any cross-slice interactions.

Give a code-only verdict:

- `Approve` only when no blocker or should-fix finding remains active.
- `Request changes` when at least one blocker or should-fix finding remains active.

Optional simplifications never force request changes. Dismissed findings do not count unless material code changes reactivated them. State the active reasons briefly.

Report separately:

- CI/check status observed at the final head.
- GitHub draft, review, mergeability, and unresolved-thread state.

These states may warn the user but must not change the code-only verdict.

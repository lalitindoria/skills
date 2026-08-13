# Review rubric

Read this file completely before slicing or reviewing a PR.

## Slicing heuristics

Build slices around behavior, not folders or arbitrary file counts.

1. Trace from entry point to observable effect: request, event, job, CLI input, or UI action through validation, domain logic, persistence, and output.
2. Keep tightly coupled code together: interface plus implementation, producer plus consumer, schema plus serializer, write path plus invalidation, and migration plus model behavior.
3. Put shared contracts and foundations before their consumers. Express dependencies through `depends_on`.
4. Use 5-15 production files as a normal size, but let a single coherent end-to-end behavior be smaller or larger.
5. Separate unrelated behaviors even when they share a directory. Combine files across directories when they form one execution path.
6. Exclude tests from slice membership. Read changed tests as claims about intended behavior and as evidence of covered or missing cases.
7. Exclude generated, vendored, snapshot, lock, and formatting-only files unless they change runtime behavior or reveal an inconsistency.
8. Keep slice IDs stable across turns. On a new head, change a slice only when its behavior boundary or dependencies changed.

For broad cross-cutting changes, create one foundation slice and separate consumer slices. Review the foundation first. For a narrow PR, one end-to-end slice is valid.

## Pass 1: correctness and specification

Look for demonstrable behavioral failures:

- unmet or contradicted acceptance criteria;
- wrong conditions, state transitions, defaults, ordering, or boundary handling;
- incomplete propagation across callers, implementations, persistence, serialization, caching, queues, or integrations;
- authorization, tenancy, privacy, validation, injection, or secret-handling regressions;
- concurrency races, non-atomic updates, retry/idempotency errors, and duplicate side effects;
- data loss, incompatible migrations, unsafe rollouts, or backward-compatibility breaks;
- error-path leaks, swallowed failures, misleading success, or retryable errors made terminal;
- contract mismatches with external or internal APIs;
- missing behavior that changed tests accidentally conceal.

Treat a test as evidence, never proof. Read the implementation and relevant callers. Do not demand behavior absent from authoritative context unless an existing repository contract clearly requires it.

## Pass 2: clarity, naming, and standards

Apply repository instructions first. Report only issues with material maintenance or correctness impact, such as:

- names that misstate domain meaning, units, ownership, lifecycle, or side effects;
- abstractions whose public contract conflicts with their implementation;
- hidden control flow, surprising mutation, or error behavior that a maintainer is likely to misuse;
- duplication that can drift across changed production paths;
- violations of documented architecture, dependency direction, logging, database, API, or language rules;
- comments that contradict code or encode an obsolete invariant.

Do not report formatting or style that automated tooling enforces. Do not impose personal preferences when the repository allows both forms.

## Pass 3: simplification, reuse, and efficiency

Prefer deletion and existing repository primitives over new machinery. Examine:

- speculative abstractions, unused extensibility, unnecessary indirection, wrappers, flags, or configuration;
- parallel helpers or types when an established primitive already expresses the same concept;
- repeated queries, N+1 access, full scans, unbounded loads, redundant serialization, or avoidable network calls;
- work performed inside loops, transactions, locks, or hot paths that can move or batch safely;
- extra state, caches, queues, or synchronization that creates invalidation and failure modes without a requirement;
- complex branches that an existing invariant, data structure, or early return removes.

Only call something inefficient when the execution path and scale make the cost credible. Offer optional simplification when the current code is correct and maintainable but a clearly smaller implementation exists.

## Attribution rules

A finding is eligible only if all are true:

1. The PR introduced the problem or materially worsened a baseline problem.
2. The behavior is supported by current-head source, not only by a stale patch or test expectation.
3. The impact is concrete and reachable under stated conditions.
4. The proposed solution fits the repository's existing contracts and scope.
5. An existing review thread, comment, or stored finding does not already cover it.

Use the merge base to test attribution. If the same issue exists at base with equivalent impact, suppress it. If the PR expands reach, raises severity, removes a guard, or makes failure substantially more likely, describe that delta explicitly.

Do not report:

- baseline defects unchanged by the PR;
- hypothetical failures that require unsupported assumptions;
- missing tests as a standalone defect;
- generated or vendored code quality;
- formatting, lint, type, or build failures without source evidence;
- taste-only rewrites;
- a concern already raised elsewhere on the PR.

## Severity

### Blocker

Use when merging creates a high-confidence risk of severe production harm or makes the stated core behavior unusable. Examples include exploitable security or tenancy breaks, likely data loss/corruption, irreversible unsafe migrations, broad outages, or a central acceptance criterion failing with no safe fallback.

### Should fix

Use for a concrete correctness, contract, security, operability, or maintainability defect that can affect users or materially raise future defect risk and should be corrected before merge. The path must be reachable and the impact more than cosmetic.

### Optional simplification

Use only when the code is correct and acceptable to merge, but a specific smaller or more idiomatic approach reduces complexity, duplication, or credible cost. Never let this category determine a request-changes verdict.

When uncertain between categories, choose the less severe one. If evidence is too weak for optional simplification, omit the finding.

## Finding format

Number findings across the slice. Use this shape:

```text
F1 · Should fix · Short imperative title
Location: path/to/file.ts:123 (current head abc1234)
Evidence: The new X calls Y after Z, while Y requires ...
Impact: When ..., the system ...
Suggested solution: Move ..., or pass ... so ...
Fingerprint: <state-script fingerprint>
```

Keep evidence factual and locally verifiable. Describe the triggering condition and execution path. Cite one primary line and add secondary locations only when they establish the path. Make the suggestion concrete without prescribing a large redesign when a narrow fix works.

If a slice has no accepted findings, report its scope and say `No findings.` Do not list discarded candidates.

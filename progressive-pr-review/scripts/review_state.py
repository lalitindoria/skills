#!/usr/bin/env python3
"""Persist resumable state for progressive PR reviews."""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Iterator


VERSION = 1
DEFAULT_ROOT = Path.home() / ".codex" / "state" / "progressive-pr-review"
SLICE_STATUSES = {"pending", "in_progress", "reviewed"}
SEVERITIES = {"blocker", "should-fix", "optional-simplification"}


class StateError(ValueError):
    pass


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def canonical_repo(value: str) -> str:
    repo = value.strip()
    repo = re.sub(r"^https?://github\.com/", "", repo)
    repo = re.sub(r"^git@github\.com:", "", repo)
    repo = re.sub(r"\.git$", "", repo).strip("/")
    if not re.fullmatch(r"[^/\s]+/[^/\s]+", repo):
        raise StateError("repository must be OWNER/REPO or a GitHub repository URL")
    return repo.lower()


def state_path(root: Path, repo: str, pr: int) -> Path:
    slug = re.sub(r"[^a-z0-9._-]+", "-", repo.lower()).strip("-")
    digest = hashlib.sha256(repo.encode()).hexdigest()[:10]
    return root / f"{slug}-{digest}" / f"pr-{pr}.json"


def fingerprint(args: argparse.Namespace) -> str:
    fields = [args.rule, args.file, args.symbol or "", args.summary]
    normalized = "\x1f".join(" ".join(value.lower().split()) for value in fields)
    return hashlib.sha256(normalized.encode()).hexdigest()[:20]


def empty_state(repo: str, pr: int, head: str, base: str | None) -> dict[str, Any]:
    timestamp = now()
    return {
        "version": VERSION,
        "repository": repo,
        "pr_number": pr,
        "base_revision": base,
        "current_head": head,
        "head_history": [{"sha": head, "observed_at": timestamp}],
        "context_sources": [],
        "slices": [],
        "findings": {},
        "posted_comments": {},
        "dismissals": {},
        "created_at": timestamp,
        "updated_at": timestamp,
    }


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise StateError(f"state not initialized: {path}") from exc
    except json.JSONDecodeError as exc:
        raise StateError(f"invalid JSON in {path}: {exc}") from exc


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f".tmp-{os.getpid()}")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


@contextlib.contextmanager
def locked_state(root: Path, repo: str, pr: int, create: bool = False) -> Iterator[tuple[Path, dict[str, Any] | None]]:
    path = state_path(root, repo, pr)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(".lock")
    with lock_path.open("a", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        state = None if create and not path.exists() else read_json(path)
        yield path, state


def emit(value: Any) -> None:
    print(json.dumps(value, indent=2, sort_keys=True))


def load_state(args: argparse.Namespace) -> tuple[Path, dict[str, Any]]:
    repo = canonical_repo(args.repo)
    path = state_path(args.state_root, repo, args.pr)
    state = read_json(path)
    if state.get("version") != VERSION:
        raise StateError(f"unsupported state version: {state.get('version')}")
    return path, state


def command_init(args: argparse.Namespace) -> None:
    repo = canonical_repo(args.repo)
    with locked_state(args.state_root, repo, args.pr, create=True) as (path, state):
        created = state is None
        if created:
            state = empty_state(repo, args.pr, args.head, args.base)
            write_json(path, state)
        elif state["repository"] != repo or state["pr_number"] != args.pr:
            raise StateError("state identity does not match requested PR")
        emit({"created": created, "path": str(path), "state": state})


def command_show(args: argparse.Namespace) -> None:
    _, state = load_state(args)
    emit(state)


def command_set_context(args: argparse.Namespace) -> None:
    repo = canonical_repo(args.repo)
    with locked_state(args.state_root, repo, args.pr) as (path, state):
        assert state is not None
        key = (args.kind, args.locator)
        existing = next((item for item in state["context_sources"] if (item["kind"], item["locator"]) == key), None)
        record = {"kind": args.kind, "locator": args.locator, "status": args.status, "updated_at": now()}
        if existing is None:
            state["context_sources"].append(record)
        else:
            existing.update(record)
        state["updated_at"] = now()
        write_json(path, state)
        emit(record)


def validate_slices(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise StateError("slice file must contain a JSON array")
    ids: set[str] = set()
    result = []
    for item in value:
        if not isinstance(item, dict):
            raise StateError("each slice must be an object")
        required = {"id", "title", "behavior", "files", "depends_on"}
        missing = required - item.keys()
        if missing:
            raise StateError(f"slice is missing fields: {', '.join(sorted(missing))}")
        if not isinstance(item["id"], str) or not item["id"] or item["id"] in ids:
            raise StateError("slice ids must be unique non-empty strings")
        if not isinstance(item["files"], list) or not all(isinstance(path, str) for path in item["files"]):
            raise StateError(f"slice {item['id']} files must be a string array")
        if not isinstance(item["depends_on"], list) or not all(isinstance(dep, str) for dep in item["depends_on"]):
            raise StateError(f"slice {item['id']} depends_on must be a string array")
        ids.add(item["id"])
        result.append({key: item[key] for key in ("id", "title", "behavior", "files", "depends_on")})
    unknown = sorted({dep for item in result for dep in item["depends_on"] if dep not in ids})
    if unknown:
        raise StateError(f"unknown slice dependencies: {', '.join(unknown)}")
    return result


def command_set_slices(args: argparse.Namespace) -> None:
    incoming = validate_slices(read_json(args.file))
    repo = canonical_repo(args.repo)
    with locked_state(args.state_root, repo, args.pr) as (path, state):
        assert state is not None
        previous = {item["id"]: item for item in state["slices"]}
        slices = []
        for item in incoming:
            old = previous.get(item["id"], {})
            membership_changed = bool(old) and (old.get("files") != item["files"] or old.get("behavior") != item["behavior"])
            item.update(
                status="pending" if membership_changed else old.get("status", "pending"),
                reviewed_head=None if membership_changed else old.get("reviewed_head"),
                recheck_files=sorted(set(item["files"]) if membership_changed else set(old.get("recheck_files", []))),
            )
            slices.append(item)
        state["slices"] = slices
        state["updated_at"] = now()
        write_json(path, state)
        emit({"slice_count": len(slices), "slices": slices})


def command_set_head(args: argparse.Namespace) -> None:
    repo = canonical_repo(args.repo)
    changed = set(args.changed_file)
    with locked_state(args.state_root, repo, args.pr) as (path, state):
        assert state is not None
        old_head = state["current_head"]
        if old_head == args.head:
            emit({"changed": False, "head": args.head, "invalidated_slices": []})
            return
        if not changed:
            raise StateError("at least one --changed-file is required when the head changes")
        invalidated = []
        for item in state["slices"]:
            overlap = sorted(changed.intersection(item["files"]))
            if overlap:
                item["status"] = "pending"
                item["recheck_files"] = sorted(set(item.get("recheck_files", [])).union(overlap))
                invalidated.append({"id": item["id"], "files": overlap})
        for finding_record in state["findings"].values():
            if finding_record.get("file") in changed:
                finding_record["needs_revalidation"] = True
        state["current_head"] = args.head
        state["head_history"].append({"sha": args.head, "previous_sha": old_head, "changed_files": sorted(changed), "observed_at": now()})
        state["updated_at"] = now()
        write_json(path, state)
        emit({"changed": True, "head": args.head, "previous_head": old_head, "invalidated_slices": invalidated})


def command_set_slice_status(args: argparse.Namespace) -> None:
    if args.status not in SLICE_STATUSES:
        raise StateError(f"invalid slice status: {args.status}")
    repo = canonical_repo(args.repo)
    with locked_state(args.state_root, repo, args.pr) as (path, state):
        assert state is not None
        item = next((item for item in state["slices"] if item["id"] == args.slice), None)
        if item is None:
            raise StateError(f"unknown slice: {args.slice}")
        item["status"] = args.status
        if args.status == "reviewed":
            item["reviewed_head"] = state["current_head"]
            item["recheck_files"] = []
        state["updated_at"] = now()
        write_json(path, state)
        emit(item)


def command_add_finding(args: argparse.Namespace) -> None:
    if args.severity not in SEVERITIES:
        raise StateError(f"invalid severity: {args.severity}")
    repo = canonical_repo(args.repo)
    fp = fingerprint(args)
    with locked_state(args.state_root, repo, args.pr) as (path, state):
        assert state is not None
        if not any(item["id"] == args.slice for item in state["slices"]):
            raise StateError(f"unknown slice: {args.slice}")
        dismissal = state["dismissals"].get(fp)
        active_dismissal = dismissal and "superseded_at_head" not in dismissal
        if active_dismissal and not args.materially_changed:
            emit({"fingerprint": fp, "suppressed": True, "duplicate": fp in state["findings"], "reason": "dismissed"})
            return
        if active_dismissal and args.materially_changed:
            dismissal["superseded_at_head"] = state["current_head"]
            dismissal["superseded_at"] = now()
        duplicate = fp in state["findings"] and not args.materially_changed
        record = {
            "fingerprint": fp,
            "slice": args.slice,
            "severity": args.severity,
            "rule": args.rule,
            "file": args.file,
            "line": args.line,
            "symbol": args.symbol,
            "summary": args.summary,
            "status": "active",
            "first_seen_head": state["findings"].get(fp, {}).get("first_seen_head", state["current_head"]),
            "last_seen_head": state["current_head"],
            "needs_revalidation": False,
            "materially_changed": args.materially_changed,
            "updated_at": now(),
        }
        state["findings"][fp] = record
        state["updated_at"] = now()
        write_json(path, state)
        emit({"fingerprint": fp, "suppressed": False, "duplicate": duplicate, "finding": record})


def command_dismiss(args: argparse.Namespace) -> None:
    repo = canonical_repo(args.repo)
    with locked_state(args.state_root, repo, args.pr) as (path, state):
        assert state is not None
        finding_record = state["findings"].get(args.fingerprint)
        if finding_record is None:
            raise StateError(f"unknown finding: {args.fingerprint}")
        finding_record["status"] = "dismissed"
        record = {"dismissed_at": now(), "head": state["current_head"], "reason": args.reason}
        state["dismissals"][args.fingerprint] = record
        state["updated_at"] = now()
        write_json(path, state)
        emit({"fingerprint": args.fingerprint, **record})


def command_resolve_finding(args: argparse.Namespace) -> None:
    repo = canonical_repo(args.repo)
    with locked_state(args.state_root, repo, args.pr) as (path, state):
        assert state is not None
        finding_record = state["findings"].get(args.fingerprint)
        if finding_record is None:
            raise StateError(f"unknown finding: {args.fingerprint}")
        finding_record.update(
            status="resolved",
            needs_revalidation=False,
            resolved_at=now(),
            resolved_head=state["current_head"],
        )
        state["updated_at"] = now()
        write_json(path, state)
        emit(finding_record)


def command_should_report(args: argparse.Namespace) -> None:
    _, state = load_state(args)
    dismissal = state["dismissals"].get(args.fingerprint)
    active_dismissal = dismissal and "superseded_at_head" not in dismissal
    finding_record = state["findings"].get(args.fingerprint)
    resolved = finding_record and finding_record.get("status") == "resolved"
    allowed = (not active_dismissal and not resolved) or args.materially_changed
    reason = (
        "materially-changed"
        if args.materially_changed and (active_dismissal or resolved)
        else "dismissed"
        if active_dismissal
        else "resolved"
        if resolved
        else "not-dismissed"
    )
    emit({"fingerprint": args.fingerprint, "should_report": allowed, "reason": reason, "known": finding_record is not None})


def command_record_comment(args: argparse.Namespace) -> None:
    repo = canonical_repo(args.repo)
    with locked_state(args.state_root, repo, args.pr) as (path, state):
        assert state is not None
        if args.fingerprint not in state["findings"]:
            raise StateError(f"unknown finding: {args.fingerprint}")
        comments = state["posted_comments"].setdefault(args.fingerprint, [])
        duplicate = any(item["comment_id"] == args.comment_id or item["url"] == args.url for item in comments)
        if not duplicate:
            comments.append({"comment_id": args.comment_id, "url": args.url, "head": state["current_head"], "posted_at": now()})
            state["updated_at"] = now()
            write_json(path, state)
        emit({"fingerprint": args.fingerprint, "duplicate": duplicate, "comments": comments})


def add_identity(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pr", required=True, type=int)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-root", type=Path, default=DEFAULT_ROOT)
    commands = parser.add_subparsers(dest="command", required=True)

    init = commands.add_parser("init")
    add_identity(init)
    init.add_argument("--head", required=True)
    init.add_argument("--base")
    init.set_defaults(handler=command_init)

    show = commands.add_parser("show")
    add_identity(show)
    show.set_defaults(handler=command_show)

    context = commands.add_parser("set-context")
    add_identity(context)
    context.add_argument("--kind", required=True)
    context.add_argument("--locator", required=True)
    context.add_argument("--status", choices=["loaded", "missing", "inaccessible", "limited"], required=True)
    context.set_defaults(handler=command_set_context)

    slices = commands.add_parser("set-slices")
    add_identity(slices)
    slices.add_argument("--file", type=Path, required=True)
    slices.set_defaults(handler=command_set_slices)

    head = commands.add_parser("set-head")
    add_identity(head)
    head.add_argument("--head", required=True)
    head.add_argument("--changed-file", action="append", default=[])
    head.set_defaults(handler=command_set_head)

    slice_status = commands.add_parser("set-slice-status")
    add_identity(slice_status)
    slice_status.add_argument("--slice", required=True)
    slice_status.add_argument("--status", required=True, choices=sorted(SLICE_STATUSES))
    slice_status.set_defaults(handler=command_set_slice_status)

    finding = commands.add_parser("add-finding")
    add_identity(finding)
    finding.add_argument("--slice", required=True)
    finding.add_argument("--severity", required=True, choices=sorted(SEVERITIES))
    finding.add_argument("--rule", required=True)
    finding.add_argument("--file", required=True)
    finding.add_argument("--line", required=True, type=int)
    finding.add_argument("--symbol")
    finding.add_argument("--summary", required=True)
    finding.add_argument("--materially-changed", action="store_true")
    finding.set_defaults(handler=command_add_finding)

    dismiss = commands.add_parser("dismiss")
    add_identity(dismiss)
    dismiss.add_argument("--fingerprint", required=True)
    dismiss.add_argument("--reason")
    dismiss.set_defaults(handler=command_dismiss)

    resolve = commands.add_parser("resolve-finding")
    add_identity(resolve)
    resolve.add_argument("--fingerprint", required=True)
    resolve.set_defaults(handler=command_resolve_finding)

    report = commands.add_parser("should-report")
    add_identity(report)
    report.add_argument("--fingerprint", required=True)
    report.add_argument("--materially-changed", action="store_true")
    report.set_defaults(handler=command_should_report)

    comment = commands.add_parser("record-comment")
    add_identity(comment)
    comment.add_argument("--fingerprint", required=True)
    comment.add_argument("--comment-id", required=True)
    comment.add_argument("--url", required=True)
    comment.set_defaults(handler=command_record_comment)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        args.handler(args)
    except StateError as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    sys.exit(main())

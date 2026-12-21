#!/usr/bin/env python3
"""OpenList CLI: browse, copy/move, remove, and watch task progress.

Stdlib only. Config comes from the environment:
  OPENLIST_URL         server base url   (default https://openlist.lubui.com:8443)
  OPENLIST_TOKEN       api token         (required, admin token can read storage mappings)
  OPENLIST_LOCAL_ROOT  writable root for copy/move targets (default /local)

Exit codes: 0 ok, 1 a task failed, 2 usage/config, 3 api error.
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_URL = "https://openlist.lubui.com:8443"
DEFAULT_LOCAL_ROOT = "/local"

STATES = {
    0: "pending",
    1: "running",
    2: "succeeded",
    3: "canceling",
    4: "canceled",
    5: "errored",
    6: "failing",
    7: "failed",
    8: "waiting_retry",
    9: "before_retry",
}
TASK_KINDS = ("copy", "move")


class ApiError(RuntimeError):
    def __init__(self, path, code, message):
        super().__init__(f"{path}: [{code}] {message}")
        self.code = code
        self.message = message


def die(msg, code=2):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def config():
    base = (os.environ.get("OPENLIST_URL") or DEFAULT_URL).rstrip("/")
    token = (os.environ.get("OPENLIST_TOKEN") or "").strip()
    if not token:
        die("OPENLIST_TOKEN is not set")
    return base, token


def local_root():
    return norm(os.environ.get("OPENLIST_LOCAL_ROOT") or DEFAULT_LOCAL_ROOT)


def norm(path):
    path = (path or "/").strip()
    if not path.startswith("/"):
        path = "/" + path
    if len(path) > 1:
        path = path.rstrip("/")
    return path or "/"


def human(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.0f}{unit}" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}TB"


def call(path, data=None, method=None, timeout=60):
    base, token = config()
    url = base + path
    body = None
    headers = {"Authorization": token}
    if data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
        method = method or "POST"
    req = urllib.request.Request(url, data=body, headers=headers, method=method or "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.load(resp)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            payload = json.loads(raw)
        except Exception:
            raise ApiError(path, exc.code, raw[:300] or exc.reason)
        raise ApiError(path, payload.get("code", exc.code), payload.get("message", raw[:300]))
    except urllib.error.URLError as exc:
        raise ApiError(path, "network", str(exc.reason))
    if payload.get("code", 200) != 200:
        raise ApiError(path, payload.get("code"), payload.get("message", ""))
    return payload.get("data")


def get_obj(path):
    """Return the fs/get payload, or None when the path does not exist."""
    try:
        return call("/api/fs/get?" + urllib.parse.urlencode({"path": norm(path)}))
    except ApiError as exc:
        if exc.code == 500 and "object not found" in (exc.message or "").lower():
            return None
        raise


def list_dir(path, refresh=False):
    """Full listing in one call: the server slices an already-materialised directory anyway,
    so per_page=0 (which it treats as "no limit") is both simpler and no slower."""
    data = call("/api/fs/list", {"path": norm(path), "page": 1, "per_page": 0, "refresh": refresh})
    return data.get("content") or []


# ---------------------------------------------------------------- commands


def cmd_doctor(args):
    base, _ = config()
    me = call("/api/me")
    print(f"server   {base}")
    print(f"user     {me['username']} (id={me['id']}, role={me['role']}, base_path={me['base_path']})")
    root = local_root()
    print(f"dst root {root}")
    found = False
    try:
        for m in mounts():
            if m["mount_path"] == root:
                found = True
                print(f"disk     {m['driver']} -> {m.get('root') or '(unknown)'}")
            elif root.startswith(m["mount_path"].rstrip("/") + "/"):
                found = True
                print(f"disk     under {m['mount_path']} ({m['driver']}) -> {m.get('root') or '(unknown)'}")
    except ApiError as exc:
        if exc.code == 403:
            print("disk     unknown (non-admin token, cannot read storage mappings)")
        else:
            raise
    if not found:
        print(f"warning  {root} does not match any mount path")
    if get_obj(root) is None:
        print(f"warning  {root} does not exist on the server")
    print("ok")


def mounts():
    data = call("/api/admin/storage/list")
    out = []
    for s in data.get("content") or []:
        root = ""
        order = ""
        try:
            addition = json.loads(s.get("addition") or "{}")
        except Exception:
            addition = {}
        for key in ("root_folder_path",):
            if addition.get(key):
                root = addition[key]
                break
        if addition.get("order_by"):
            order = addition["order_by"]
            if order and order != "none":
                order += ":" + (addition.get("order_direction") or "asc")
            else:
                order = "driver default"
        out.append(
            {
                "id": s.get("id"),
                "driver": s.get("driver"),
                "mount_path": norm(s.get("mount_path")),
                # addition also holds cookies and refresh tokens: keep only the root field
                "root": root,
                "status": s.get("status"),
                "readonly": s.get("readonly"),
                "order": order,
            }
        )
    return out


def cmd_mounts(args):
    rows = mounts()
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    width = max(len(r["mount_path"]) for r in rows) if rows else 10
    print(f"{'MOUNT'.ljust(width)}  {'DRIVER':<18} {'STATUS':<8} {'ORDER':<14} ROOT ON DISK")
    for r in sorted(rows, key=lambda x: x["mount_path"]):
        status = str(r["status"] or "-")
        if len(status) > 8:
            status = status[:8]
        print(
            f"{r['mount_path'].ljust(width)}  {str(r['driver']):<18} {status:<8} "
            f"{(r['order'] or '-'):<14} {r['root'] or '-'}"
        )


def cmd_ls(args):
    path = norm(args.path)
    items = list_dir(path, refresh=args.refresh)
    if args.json:
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return
    if args.filter:
        needle = args.filter.lower()
        items = [o for o in items if needle in o["name"].lower()]
    # server order is the storage's own order (what the web ui shows); only re-sort when asked
    if args.sort == "name":
        items.sort(key=lambda o: o["name"].lower())
    elif args.sort == "size":
        items.sort(key=lambda o: o["size"], reverse=True)
    elif args.sort == "time":
        items.sort(key=lambda o: o["modified"], reverse=True)
    if args.dirs_first:
        items.sort(key=lambda o: not o["is_dir"])
    if not items:
        print("(empty)")
        return
    for o in items:
        kind = "d" if o["is_dir"] else "-"
        size = "-" if o["is_dir"] else human(o["size"])
        print(f"{kind} {size:>9}  {o['modified'][:19]}  {o['name']}")
    shown = len(items)
    print(f"\n{shown} entries under {path}")


def cmd_search(args):
    parent = norm(args.parent)
    data = call("/api/fs/search", {"parent": parent, "keywords": args.keyword, "scope": args.scope, "page": args.page, "per_page": args.size})
    items = data.get("content") or []
    total = data.get("total", len(items))
    if args.json:
        print(json.dumps({"parent": parent, "keyword": args.keyword, "total": total, "content": items}, ensure_ascii=False, indent=2))
        return
    if not items:
        print("(no matches)")
        return
    for o in items:
        p = (o["parent"].rstrip("/") or "") + "/" + o["name"]
        kind = "d" if o["is_dir"] else "-"
        size = "-" if o["is_dir"] else human(o["size"])
        print(f"{kind} {size:>9}  {p}")
    print(f"\n{len(items)} shown, {total} total matches (page {args.page}, size {args.size})")

def cmd_stat(args):
    obj = get_obj(args.path)
    if obj is None:
        die(f"not found: {norm(args.path)}", 3)
    if args.json:
        print(json.dumps(obj, ensure_ascii=False, indent=2))
        return
    print(f"path     {norm(args.path)}")
    print(f"name     {obj['name']}")
    print(f"type     {'dir' if obj['is_dir'] else 'file'}")
    if not obj["is_dir"]:
        print(f"size     {human(obj['size'])} ({obj['size']} bytes)")
    print(f"modified {obj['modified']}")
    print(f"provider {obj.get('provider') or '-'}")
    if obj.get("raw_url"):
        print(f"raw_url  {obj['raw_url']}")


def guard_dst(dst, allow_any):
    root = local_root()
    if allow_any:
        return
    if dst != root and not dst.startswith(root.rstrip("/") + "/"):
        die(f"destination {dst} is outside {root}; pass --allow-any-dst to write elsewhere")


def cmd_transfer(args, endpoint, label):
    dst = norm(args.to)
    guard_dst(dst, args.allow_any_dst)
    if get_obj(dst) is None:
        if not args.mkdir:
            die(f"destination {dst} does not exist (add --mkdir to create it)")
        call("/api/fs/mkdir", {"path": dst})

    groups = {}
    for raw in args.srcs:
        src = norm(raw)
        if get_obj(src) is None:
            die(f"source not found: {src}")
        parent, name = os.path.split(src)
        groups.setdefault(parent or "/", []).append(name)

    payload = []
    for src_dir, names in groups.items():
        payload.append({"src_dir": src_dir, "names": names, "dst_dir": dst})

    if args.dry_run:
        for g in payload:
            for name in g["names"]:
                print(f"would {label} {g['src_dir'].rstrip('/')}/{name} -> {dst}")
        return

    tasks = []
    for body in payload:
        body.update(
            {
                "overwrite": args.overwrite,
                "skip_existing": args.skip_existing,
                "merge": args.merge,
            }
        )
        try:
            data = call(endpoint, body)
        except ApiError as exc:
            if exc.code == 403 and "exists" in (exc.message or ""):
                die(
                    f"{exc.message}; rerun with --skip-existing to keep the old file "
                    "or --overwrite to replace it",
                    3,
                )
            raise
        tasks.extend((data or {}).get("tasks") or [])
        if not (data or {}).get("tasks"):
            print(f"{label}: {(data or {}).get('message', 'completed immediately')}")

    if not tasks:
        return
    if args.json:
        print(json.dumps({"dst": dst, "tasks": tasks}, ensure_ascii=False, indent=2))
        return
    for t in tasks:
        print(f"task {t['id']}  {STATES.get(t['state'], t['state'])}  -> {dst}")
    print(f"\n{len(tasks)} {label} task(s) queued. Track with: openlist.py tasks --watch")
    if args.watch:
        return watch(kinds=TASK_KINDS, interval=args.interval, timeout=args.timeout, quiet=False)


def cmd_rm(args):
    groups = {}
    for raw in args.paths:
        path = norm(raw)
        obj = get_obj(path)
        if obj is None:
            die(f"not found: {path}", 3)
        if path == "/":
            die("refusing to remove /")
        parent, name = os.path.split(path)
        groups.setdefault(parent or "/", []).append((name, obj))

    total = sum(o["size"] for items in groups.values() for _, o in items if not o["is_dir"])
    print(f"about to remove {sum(len(v) for v in groups.values())} item(s), {human(total)} of files:", flush=True)
    for parent, items in groups.items():
        for name, obj in items:
            print(f"  {'d' if obj['is_dir'] else '-'} {human(obj['size']):>9}  {parent.rstrip('/')}/{name}", flush=True)
    if args.dry_run:
        return
    if not args.yes:
        die("refusing to delete without --yes", 2)
    for parent, items in groups.items():
        call("/api/fs/remove", {"dir": parent, "names": [n for n, _ in items]})
    print("removed")


def fetch_tasks(kinds, which):
    out = []
    for kind in kinds:
        try:
            data = call(f"/api/task/{kind}/{which}")
        except ApiError as exc:
            if exc.code == 404:
                continue
            raise
        for t in data or []:
            t["_kind"] = kind
            out.append(t)
    return out


def bar(pct, width=20):
    filled = int(round(max(0.0, min(100.0, pct)) / 100 * width))
    return "#" * filled + "-" * (width - filled)


def watch(kinds, interval, timeout, quiet=False, json_out=False):
    start = time.time()
    speed_state = {}
    printed = {}
    while True:
        undone = fetch_tasks(kinds, "undone")
        done = fetch_tasks(kinds, "done")
        now = time.time()
        for t in undone:
            pct = min(100.0, float(t.get("progress") or 0))
            total = float(t.get("total_bytes") or 0)
            done_bytes = total * pct / 100
            prev = speed_state.get(t["id"])
            speed_state[t["id"]] = (done_bytes, now)
            speed = 0.0
            if prev and now > prev[1] and done_bytes > prev[0]:
                speed = (done_bytes - prev[0]) / (now - prev[1])
            eta = ""
            if speed > 0 and total > done_bytes:
                eta = f"  eta {int((total - done_bytes) / speed)}s"
            line = (
                f"{t['_kind']:<5} [{bar(pct)}] {pct:5.1f}%  "
                f"{human(done_bytes)}/{human(total)}  "
                f"{human(speed)}/s{eta}  {t['status'] or STATES.get(t['state'], t['state'])}  {t['name']}"
            )
            key = (t["id"], t["state"], int(pct))
            if not quiet and printed.get(t["id"]) != key:
                print(line, flush=True)
                printed[t["id"]] = key
        if not undone:
            break
        if timeout and now - start > timeout:
            print(f"timeout after {int(now - start)}s: {len(undone)} task(s) still running", file=sys.stderr)
            return 1
        time.sleep(interval)

    elapsed = time.time() - start
    failed = [t for t in done if t.get("state") != 2]
    ok = [t for t in done if t.get("state") == 2]
    for t in done:
        state = STATES.get(t.get("state"), t.get("state"))
        print(
            f"{state:<9} {human(t.get('total_bytes') or 0):>9}  {t['name']}"
            + (f"\n          error: {t['error']}" if t.get("error") else "")
        )
    print(
        f"\n{len(ok)} succeeded, {len(failed)} failed/canceled, "
        f"{human(sum(t.get('total_bytes') or 0 for t in ok))} in {elapsed:.1f}s"
    )
    return 0 if not failed else 1


def cmd_tasks(args):
    kinds = args.kind or list(TASK_KINDS)
    if args.watch:
        return watch(kinds, args.interval, args.timeout, quiet=args.quiet)
    undo = fetch_tasks(kinds, "undone")
    done = fetch_tasks(kinds, "done")
    if args.json:
        print(json.dumps({"undone": undo, "done": done}, ensure_ascii=False, indent=2))
        return
    if not undo and not done:
        print("(no tasks)")
        return
    for t in undo:
        pct = min(100.0, float(t.get("progress") or 0))
        print(f"[{bar(pct)}] {pct:5.1f}%  {t['id']}  {t['_kind']}  {t['status'] or '-'}  {t['name']}")
    for t in done:
        state = STATES.get(t.get("state"), t.get("state"))
        print(f"{state:<9}        {t['id']}  {t['_kind']}  {human(t.get('total_bytes') or 0)}  {t['name']}")
        if t.get("error"):
            print(f"                     error: {t['error']}")


def cmd_task_action(args):
    kinds = args.kind or list(TASK_KINDS)
    last = None
    for kind in kinds:
        try:
            if args.action == "clear_some":
                call(f"/api/task/{kind}/{args.action}", None, method="POST")
            else:
                call(f"/api/task/{kind}/{args.action}?tid={urllib.parse.quote(args.tid)}", None, method="POST")
            print(f"{args.action} {args.tid} ({kind})")
            return
        except ApiError as exc:
            last = exc
    raise last


def cmd_clear_done(args):
    kinds = args.kind or list(TASK_KINDS)
    for kind in kinds:
        try:
            call(f"/api/task/{kind}/clear_done", {})
            print(f"cleared {kind}")
        except ApiError as exc:
            if exc.code != 404:
                raise


# ---------------------------------------------------------------- parser


def main(argv=None):
    argv = list(argv if argv is not None else sys.argv[1:])
    # --json is accepted before or after the subcommand
    want_json = "--json" in argv
    argv = [a for a in argv if a != "--json"]
    parser = argparse.ArgumentParser(prog="openlist.py", description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="machine readable output")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor", help="check token, server and local root mapping")
    sub.add_parser("mounts", help="list storage mounts with their on-disk root (admin)")

    p = sub.add_parser("ls", help="list a directory")
    p.add_argument("path", nargs="?", default="/")
    p.add_argument("--refresh", action="store_true", help="refresh the remote listing cache")
    p.add_argument("--filter", help="substring match on name")
    p.add_argument(
        "--sort",
        choices=["server", "name", "size", "time"],
        default="server",
        help="server (default, same order as the web ui), name, size, or modified time",
    )
    p.add_argument("--dirs-first", action="store_true", help="group directories above files")

    p = sub.add_parser("search", help="search files by name (needs search_index enabled on the server)")
    p.add_argument("keyword")
    p.add_argument("--parent", default="/", help="directory to search under")
    p.add_argument("--scope", type=int, choices=[0, 1, 2], default=0, help="0 all, 1 dirs, 2 files")
    p.add_argument("--page", type=int, default=1)
    p.add_argument("--size", type=int, default=100)

    p = sub.add_parser("stat", help="show one object, including raw_url")
    p.add_argument("path")

    for name, endpoint, label in (("copy", "/api/fs/copy", "copy"), ("move", "/api/fs/move", "move")):
        p = sub.add_parser(name, help=f"{label} files/dirs to a directory")
        p.add_argument("srcs", nargs="+")
        p.add_argument("--to", required=True)
        p.add_argument("--overwrite", action="store_true")
        p.add_argument("--skip-existing", action="store_true")
        p.add_argument("--merge", action="store_true", help="merge into an existing destination dir")
        p.add_argument("--mkdir", action="store_true", help="create the destination dir if missing")
        p.add_argument("--allow-any-dst", action="store_true", help="allow destinations outside OPENLIST_LOCAL_ROOT")
        p.add_argument("--dry-run", action="store_true")
        p.add_argument("--watch", action="store_true", help="follow progress after queueing")
        p.add_argument("--interval", type=float, default=2.0)
        p.add_argument("--timeout", type=int, default=1800)
        p.set_defaults(func=lambda a, e=endpoint, l=label: cmd_transfer(a, e, l))

    p = sub.add_parser("rm", help="permanently remove files/dirs")
    p.add_argument("paths", nargs="+")
    p.add_argument("--yes", action="store_true")
    p.add_argument("--dry-run", action="store_true")

    p = sub.add_parser("tasks", help="show tasks; --watch follows progress")
    p.add_argument("--kind", action="append", help="copy/move (repeatable)")
    p.add_argument("--watch", action="store_true")
    p.add_argument("--quiet", action="store_true")
    p.add_argument("--interval", type=float, default=2.0)
    p.add_argument("--timeout", type=int, default=1800)
    p.set_defaults(func=cmd_tasks)

    for action in ("cancel", "retry"):
        p = sub.add_parser(action, help=f"{action} a task by id")
        p.add_argument("tid")
        p.add_argument("--kind", action="append")
        p.set_defaults(func=cmd_task_action, action=action)

    p = sub.add_parser("clear-done", help="drop finished tasks from the list")
    p.add_argument("--kind", action="append")
    p.set_defaults(func=cmd_clear_done)

    args = parser.parse_args(argv)
    args.json = want_json
    args.func = getattr(args, "func", None) or globals()["cmd_" + args.cmd]
    try:
        return args.func(args) or 0
    except ApiError as exc:
        print(f"api error: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())

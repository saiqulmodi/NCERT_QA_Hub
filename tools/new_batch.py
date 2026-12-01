"""Moves new NEET questions into the hub as an append-only batch (index phase 2, 01-Dec-2026, index decisions 1 to 9).

    python -B tools/new_batch.py hold new.json --folder botany-11     # the next block of ids, gate, then holding
    python -B tools/new_batch.py publish b30001-30100                 # after review/batches/b30001-30100.json exists
    python -B tools/new_batch.py check                                # published batches unchanged since their first commit
    ... -- --min-per-tier 3                                           # anything after -- goes to tools/check_bank.py

hold     Reads the incoming records (a list or {"questions": [...]}, 1 to 100; without ids, or with exactly the ids handed
         out) and takes the block [nextId, nextId + 99] from index/catalog.json (decisions 1 and 2). The block is refused
         when any id in it is already used or another held or published block overlaps it: rebuild the index first. The
         questions get the block's ids in order, then the full tools/check_bank.py gate runs in incoming mode
         (--incoming-batch). Only on PASS is holding/neet/<name>.json written. From then on its ids count as used. The
         holding file also records the review sample: 10 random questions plus every wording-flagged one (decision 4).
publish  Needs review/batches/<name>.json with reviewer, review_date, "checked" (every sample and flagged id, each
         {"id", "ok"}), result "pass", and optionally "dropped" [{"id", "reason"}]. One answer marked wrong (ok false)
         sends the whole batch back: nothing is published. The gate runs again on the questions to publish. Then
         banks/neet/<folder>/<name>.json is written and never overwritten, the block's dropped and unfilled ids are added to
         banks/neet/void-ids.json (append-only, never reused), and the holding file is removed.
check    Every banks/neet batch ever committed is still at its path, byte-identical to its first commit, with no uncommitted
         change, and the void file only ever grew.
Nothing is written unless every check passes, and no existing file under banks/ is ever replaced.
"""
import argparse, contextlib, datetime, io, json, os, random, subprocess, sys, tempfile

sys.dont_write_bytecode = True
HUB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HUB, "tools"))
import check_bank as C  # noqa: E402

CATALOG = "index/catalog.json"
HOLDING_DIR = C.HOLDING_DIRS[0]
BANKS_DIR = C.BANKS_DIRS[0]
SAMPLE = 10


class Refused(Exception):
    pass


# ---------------- small helpers ----------------
def rel(root, *parts):
    return os.path.join(root, *parts)


def dump(doc):
    """A batch document with one question per line (easy to review and to diff), LF line endings."""
    head = {k: v for k, v in doc.items() if k != "questions"}
    body = ",\n".join("  " + json.dumps(r, ensure_ascii=False) for r in doc["questions"])
    return json.dumps(head, ensure_ascii=False)[:-1] + ', "questions": [\n' + body + "\n]}\n"


def write_new(path, text):
    """Writes a file that must not exist yet (mode 'x': an existing file is never overwritten)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "x", encoding="utf-8", newline="\n") as f:
        f.write(text)


def gate(root, game, batch_path, gate_args):
    """The full check_bank.py gate with --incoming-batch. Returns (passed, printed output)."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = C.main(["--root", root, "--game", game, "--incoming-batch", batch_path, *gate_args])
    text = out.getvalue()
    return code == 0 and text.rstrip().endswith("ALL BANK RULES PASS"), text


def gate_on(root, game, doc, gate_args):
    """Runs the gate on doc written to a temporary file outside the hub."""
    with tempfile.TemporaryDirectory(prefix="newbatch-") as tmp:
        p = os.path.join(tmp, doc["batch"] + ".json")
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(dump(doc))
        return gate(root, game, p, gate_args)


def used_blocks(root):
    """(first, last, path) of every published and held block."""
    out = []
    for p in C.batch_files(root):
        b = C.parse_block(p)
        if b:
            out.append((b[0], b[1], p))
    for p, _ in C.load_holding_docs(root, C.HOLDING_DIRS):
        b = C.parse_block(p)
        if b:
            out.append((b[0], b[1], p))
    return out


# ---------------- hold ----------------
def hold(root, game, incoming, folder, gate_args, today=None):
    today = today or datetime.date.today().isoformat()
    with open(os.path.join(root, CATALOG), encoding="utf-8") as f:
        first = json.load(f)["banks"]["neet"]["nextId"]
    if C.block_problems(C.block_name(first)):
        raise Refused(f"{CATALOG} nextId {first} does not start a block of {C.BATCH_SIZE} from {C.FIRST_NEW_ID}")
    name, last = C.block_name(first), first + C.BATCH_SIZE - 1
    for f0, l0, p in used_blocks(root):
        if first <= l0 and f0 <= last:
            raise Refused(f"block {name} from {CATALOG} nextId is already taken by {p}: run python -B tools/build_index.py "
                          "and commit the index first")
    void = {C._vid(x) for x in C.load_void(root) or []}
    if void & set(range(first, last + 1)):
        raise Refused(f"block {name} holds void ids: run python -B tools/build_index.py and commit the index first")
    with open(incoming, encoding="utf-8-sig") as f:
        recs = C._records(json.load(f))
    if not 1 <= len(recs) <= C.BATCH_SIZE:
        raise Refused(f"{incoming}: {len(recs)} questions; a batch holds 1 to {C.BATCH_SIZE}")
    out = []
    for k, r in enumerate(recs):
        want = first + k
        if "id" in r and r["id"] != want:
            raise Refused(f"{incoming}: question #{k + 1} has id {r['id']!r}; the ids handed out are {first} to {first + len(recs) - 1} in order")
        out.append(dict({"id": want}, **{x: v for x, v in r.items() if x != "id"}))
    doc = {"bank": "neet", "batch": name, "folder": folder, "block": [first, last], "held_on": today, "questions": out}
    hold_path = rel(root, HOLDING_DIR, name + ".json")
    if os.path.exists(hold_path):
        raise Refused(f"{HOLDING_DIR}/{name}.json already exists; it is never overwritten")
    ok, text = gate_on(root, game, doc, gate_args)
    if not ok:
        raise Refused("the gate failed; nothing was written:\n" + text)
    _, _, qs, _, _ = C.load_records(root, game)
    flagged = C.batch_flags(qs, out)
    ids = [r["id"] for r in out]
    sample = sorted(random.SystemRandom().sample(ids, min(SAMPLE, len(ids))))
    doc = {"bank": "neet", "batch": name, "folder": folder, "block": [first, last], "held_on": today, "gate": "PASS",
           "sample": sample, "flagged": flagged, "questions": out}
    write_new(hold_path, dump(doc))
    to_check = sorted(set(sample) | set(flagged))
    print(f"held {len(out)} questions as {HOLDING_DIR}/{name}.json (ids {first} to {first + len(out) - 1}, block {first}-{last}); gate PASS")
    print(f"review sample: {', '.join(map(str, sample))}; wording-flagged: {', '.join(map(str, flagged)) or 'none'}")
    print(f"to publish, write {C.REVIEW_DIR}/{name}.json, for example:")
    print(json.dumps({"batch": name, "reviewer": "<name>", "review_date": "<YYYY-MM-DD>",
                      "checked": [{"id": i, "ok": True, "note": ""} for i in to_check[:2]] + (["..."] if len(to_check) > 2 else []),
                      "dropped": [], "result": "pass"}, ensure_ascii=False))
    return hold_path


# ---------------- publish ----------------
def review_ok(review, held, name):
    """Problems with a review file against its holding file (empty = may publish)."""
    if review is None:
        return [f"no review file {C.REVIEW_DIR}/{name}.json: a batch is never published without one"]
    out = [f"review file: missing {k}" for k in C.REVIEW_REQUIRED if not review.get(k)]
    try:
        datetime.date.fromisoformat(str(review.get("review_date")))
    except ValueError:
        out.append(f"review file: review_date {review.get('review_date')!r} is not YYYY-MM-DD")
    if review.get("batch") not in (None, name):
        out.append(f"review file: batch {review.get('batch')!r} is not {name}")
    checked = {c.get("id"): c for c in review.get("checked", []) if isinstance(c, dict)}
    need = set(held.get("sample", [])) | set(held.get("flagged", []))
    if len(held.get("sample", [])) < min(SAMPLE, len(held["questions"])):
        out.append(f"holding file: the review sample has fewer than {SAMPLE} questions")
    missing = sorted(need - set(checked))
    if missing:
        out.append(f"review file: not checked: ids {', '.join(map(str, missing))} (the 10 random plus every flagged one)")
    wrong = sorted(i for i, c in checked.items() if c.get("ok") is not True)
    if wrong:
        out.append(f"review file: ids {', '.join(map(str, wrong))} not marked ok: one wrong answer sends the whole batch back")
    if review.get("result") != "pass":
        out.append(f"review file: result {review.get('result')!r}, not 'pass'")
    ids = {r["id"] for r in held["questions"]}
    for d in review.get("dropped", []):
        if not isinstance(d, dict) or d.get("id") not in ids or not d.get("reason"):
            out.append(f"review file: dropped entry {d!r} needs an id of this batch and a reason")
    return out


def publish(root, game, name, gate_args, today=None):
    today = today or datetime.date.today().isoformat()
    name = name.replace(".json", "")
    if C.block_problems(name):
        raise Refused(C.block_problems(name)[0])
    hold_path = rel(root, HOLDING_DIR, name + ".json")
    if not os.path.exists(hold_path):
        raise Refused(f"{HOLDING_DIR}/{name}.json does not exist: hold the batch first")
    held = C._json(hold_path)
    folder = held.get("folder")
    target = rel(root, BANKS_DIR, str(folder), name + ".json")
    if os.path.exists(target):
        raise Refused(f"{BANKS_DIR}/{folder}/{name}.json is already published; a published file is never overwritten")
    review = C.load_review(root, name)
    problems = review_ok(review, held, name)
    if problems:
        raise Refused("not published:\n  - " + "\n  - ".join(problems))
    dropped = {d["id"]: d["reason"] for d in review.get("dropped", [])}
    keep = [r for r in held["questions"] if r["id"] not in dropped]
    if not keep:
        raise Refused("every question was dropped; nothing to publish")
    first, last = held["block"]
    doc = {"bank": "neet", "batch": name, "folder": folder, "block": [first, last], "review": f"{C.REVIEW_DIR}/{name}.json",
           "reviewer": review["reviewer"], "review_date": review["review_date"], "published_on": today, "questions": keep}
    ok, text = gate_on(root, game, doc, gate_args)
    if not ok:
        raise Refused("the gate failed; nothing was written:\n" + text)
    void_path = rel(root, C.VOID_FILE)
    void_doc = C._json(void_path) if os.path.exists(void_path) else {
        "bank": "neet", "note": "Append-only (tools/new_batch.py): ids dropped from a batch or never filled. A void id is never reused.",
        "void": []}
    have = {C._vid(x) for x in void_doc["void"]}
    held_ids = {r["id"] for r in held["questions"]}
    new_void = [{"id": i, "batch": name, "reason": f"dropped in review: {dropped[i]}" if i in dropped else
                 ("held, not published" if i in held_ids else "not filled"), "date": today}
                for i in range(first, last + 1) if i not in {r["id"] for r in keep} and i not in have]
    write_new(target, dump(doc))
    void_doc["void"] = void_doc["void"] + new_void
    tmp = void_path + ".tmp"
    with open(tmp, "x", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(void_doc, ensure_ascii=False, indent=1) + "\n")
    os.replace(tmp, void_path)
    os.remove(hold_path)
    print(f"published {BANKS_DIR}/{folder}/{name}.json: {len(keep)} questions; {len(new_void)} ids of block {first}-{last} "
          f"recorded as void ({len(dropped)} dropped in review); {HOLDING_DIR}/{name}.json removed")
    print("next: python -B tools/build_index.py, then commit the batch, the review file, the void file and the index")
    return target


# ---------------- check (git) ----------------
def git(root, *args):
    r = subprocess.run(["git", *args], cwd=root, capture_output=True)
    if r.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.decode('utf-8', 'replace').strip()}")
    return r.stdout.decode("utf-8", "replace")


def immutable_problems(root):
    """Every batch file ever committed under banks/neet: still there, byte-identical to its first commit, no
    uncommitted change; the void file's entries only ever grew (each committed version starts with the previous one)."""
    out = []
    added = sorted({p for p in git(root, "log", "--format=", "--name-only", "--diff-filter=A", "--", BANKS_DIR).split("\n")
                    if p.endswith(".json") and C.parse_block(p)})
    head = set(git(root, "ls-tree", "-r", "--name-only", "HEAD", "--", BANKS_DIR).split("\n")) if added else set()
    for p in added:
        firsts = git(root, "log", "--reverse", "--diff-filter=A", "--format=%H", "--", p).split()
        if p not in head:
            out.append(f"{p}: published at {firsts[0][:7]} but no longer at that path (deleted or renamed)")
            continue
        a, b = git(root, "rev-parse", f"{firsts[0]}:{p}").strip(), git(root, "rev-parse", f"HEAD:{p}").strip()
        if a != b:
            out.append(f"{p}: changed since its first commit {firsts[0][:7]}")
    dirty = [ln for ln in git(root, "status", "--porcelain", "--", BANKS_DIR).split("\n") if ln.strip()]
    for ln in dirty:
        p = ln[3:].strip().strip('"')
        if p in added:
            out.append(f"{p}: uncommitted change ({ln[:2].strip()})")
    prev = None
    for h in git(root, "log", "--reverse", "--format=%H", "--", C.VOID_FILE).split():
        try:
            cur = [C._vid(x) for x in json.loads(git(root, "show", f"{h}:{C.VOID_FILE}")).get("void", [])]
        except (RuntimeError, ValueError):
            cur = []
        if prev is not None and cur[:len(prev)] != prev:
            out.append(f"{C.VOID_FILE}: commit {h[:7]} removed or reordered void ids")
        prev = cur
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    gate_args = argv[argv.index("--") + 1:] if "--" in argv else []
    argv = argv[:argv.index("--")] if "--" in argv else argv
    ap = argparse.ArgumentParser(description="Hold, publish and check append-only NEET batches.")
    ap.add_argument("--root", default=HUB, help="hub folder (default: this hub)")
    ap.add_argument("--game", default=C.GAME_FILE)
    sub = ap.add_subparsers(dest="cmd", required=True)
    h = sub.add_parser("hold", help="hand out the next block, gate the incoming records, write them to holding")
    h.add_argument("incoming")
    h.add_argument("--folder", required=True, help="<chip>-<class>, e.g. botany-11")
    p = sub.add_parser("publish", help="publish a reviewed batch from holding to banks")
    p.add_argument("name", help="b<first>-<last>")
    sub.add_parser("check", help="published batches unchanged since their first commit")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        if a.cmd == "hold":
            hold(a.root, a.game, a.incoming, a.folder, gate_args)
        elif a.cmd == "publish":
            publish(a.root, a.game, a.name, gate_args)
        else:
            bad = immutable_problems(a.root)
            print("published batches unchanged" if not bad else "PUBLISHED BATCH CHANGED:\n  - " + "\n  - ".join(bad))
            return 1 if bad else 0
    except Refused as e:
        print(f"REFUSED: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

# HUB COPY of FAILSPAN tools/check_bank.py (FAILSPAN commit 46c8a77), extended for this hub. FAILSPAN's file is not
# edited; its row-format code below is unchanged and runs with --rows. The record-format part is new (29-Nov-2026).
"""Question bank checker for the NCERT QA Hub. Read-only: it never writes to the hub.

    python tools/check_bank.py                            # the id-based NEET bank of games/ecossynthetica.json, active quarter
    python tools/check_bank.py --quarter q2               # another quarter
    python tools/check_bank.py --incoming new.json        # also check new id-based questions
    python tools/check_bank.py --incoming-batch b.json    # a new batch (tools/new_batch.py), strict rules
    python tools/check_bank.py --list-removals            # print every id a duplicate cleanup would remove
    python tools/check_bank.py --rows --root <game>       # FAILSPAN's row-format checker, unchanged

Record-format gate (problems are listed by tier and question id, not by row):
  ids         unique integers; each bank file in ascending id order (new ids only appended); an id is never reused:
              not in the archive or holding folders (archive/neet, holding/neet, when present), not for another
              question in another quarter; incoming ids must be above every id ever used
  options     4 options and an answer index that points at one of them
  fields      topic, chip (mappings/neet-topic-chip.json by subject and topic), tier (from the game config), source
              and licence (the question's own, else the bank-level record provenance/neet-<quarter>.json); the chip
              must be one its tier offers; reviewer and review_date required only for MBBS
  similar     similar_key() (tools/similar.py): at most 2 similar per group across the bank and holding, never two
              with identical numbers, no live question repeating an archived one
  sizes       at least 100 live questions per tier and 30 per chip in it
  shipped     the active quarter's files within settings.maxShippedBytes (5 MB)
  new batches (only when banks/neet, holding/neet or banks/neet/void-ids.json exist; index phase 2) published batches
              banks/neet/<chip>-<class>/b<first>-<last>.json are live in every quarter: blocks of 100 ids from 30001,
              no two blocks overlapping, ids inside their block, class and chip of the folder, own source and
              licence, no text-only word, a passing review file review/batches/<name>.json; holding files are blocks
              too; void ids are never reused. --incoming-batch applies the same rules to a batch on its way in.
Flags (shown, never a failure): Biology wording (>= 80% of words shared, not already similar), Bengali missing,
text-only words ("figure", "diagram", "shown", "structure of", "label").
Exit code 0 when every rule passes, 1 when one is broken.

FAILSPAN's original description of the row-format checker:
Question bank checker (owner rules, 28-Nov-2026). Read-only: it never writes to the project.

    python tools/check_bank.py                      # check the shipped bank (data/q/*.json, data/levels.json)
    python tools/check_bank.py --incoming new.json  # also check a file of new questions against the bank and archive

Rules checked:
  a) rule 7: across the whole bank at most MAX_SIMILAR live questions per similar group (see similar_key) and never
     two in a group with identical numbers;
  b) rule 9: every class has at least MIN_PER_CLASS live questions;
  c) every live question has OPTIONS options and an answer index that points at one of them;
  d) no file under the archive folder is referenced by the game code (CODE_FILES). The service worker's guard that
     keeps the archive OUT of the cache names the folder itself ("/data/archive/"), and that is allowed.
Exit code 0 when every rule passes, 1 when one is broken (each problem is listed with its group, class and row).

Reusable by the other games: everything game-specific is a setting below or a command-line option.
"""
import argparse
import glob
import json
import os
import re
import sys
from collections import defaultdict

# ---------------- settings (override on the command line) ----------------
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # the game folder
DATA_DIR = "data"                     # relative to ROOT
LEVELS_FILE = "levels.json"           # in DATA_DIR: {"levels": [{LEVEL_KEY: ..., NAME_KEY: ...}, ...]} in class order
QUESTION_DIR = "q"                    # in DATA_DIR: <level>.json = {"s": [subjects], "q": [row or null, ...]}
LEVEL_KEY, NAME_KEY = "l", "name"
ROW_SUBJECT, ROW_QUESTION, ROW_OPTIONS, ROW_ANSWER = 0, 1, 2, 3     # a row: [subject index, question, options, answer, ...]
ARCHIVE_DIR = "data/archive"          # relative to ROOT; removed questions, never shipped
CODE_FILES = ["sw.js", "index.html", "js/*.js"]                      # relative to ROOT
MAX_SIMILAR = 2
MIN_PER_CLASS = 100
OPTIONS = 4
SHOW = 30                             # problems listed per rule (the counts always cover all of them)


# ---------------- the one definition of "similar": tools/similar.py ----------------
sys.dont_write_bytecode = True        # importing it must not leave a __pycache__ in tools/ (this checker never writes)
from similar import similar_key  # noqa: E402  (shared with BridgeWorks and EcosSynthetica)


# ---------------- loading ----------------
def load_bank(data_dir):
    """The live questions in class order: dicts with cls (name), level, row, q, o, a, shape, nums."""
    with open(os.path.join(data_dir, LEVELS_FILE), encoding="utf-8") as f:
        levels = json.load(f)["levels"]
    classes, qs = [], []
    for lv in levels:
        level, name = lv[LEVEL_KEY], lv.get(NAME_KEY, str(lv[LEVEL_KEY]))
        with open(os.path.join(data_dir, QUESTION_DIR, f"{level}.json"), encoding="utf-8") as f:
            rows = json.load(f)["q"]
        live = 0
        for i, row in enumerate(rows):
            if not row:
                continue
            live += 1
            shape, nums = similar_key(str(row[ROW_QUESTION]))
            qs.append(dict(cls=name, level=level, row=i, q=row[ROW_QUESTION], o=row[ROW_OPTIONS] if len(row) > ROW_OPTIONS else None,
                           a=row[ROW_ANSWER] if len(row) > ROW_ANSWER else None, shape=shape, nums=nums))
        classes.append((name, live))
    return classes, qs


def load_archive(archive_dir):
    """Archived questions: dicts with cls, row, q, eligible_after (from every .json file in the archive folder)."""
    out = []
    for path in sorted(glob.glob(os.path.join(archive_dir, "*.json"))):
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        for x in d.get("questions", []):
            text = x.get("question") or (x.get("original_row") or [None, ""])[ROW_QUESTION]
            out.append(dict(cls=x.get("cls", "?"), row=x.get("row", "?"), q=text, eligible_after=x.get("eligible_after", d.get("eligible_after")),
                            file=os.path.basename(path)))
    return out


def where(q):
    return f"{q['cls']} row {q['row']}"


# ---------------- the rules ----------------
def check_similar(qs, max_similar):
    """Rule 7. Returns (problems, groups over the limit, groups with a repeat, questions the cleanup would remove)."""
    groups = defaultdict(list)
    for q in qs:
        groups[q["shape"]].append(q)
    problems, over, repeats, remove = [], 0, 0, 0
    for shape, g in groups.items():
        if len(g) < 2:
            continue
        distinct = len({q["nums"] for q in g})
        if len(g) > max_similar:
            over += 1
            problems.append(f"{len(g)} similar questions (max {max_similar}): {', '.join(where(q) for q in g[:8])}"
                            f"{' ...' if len(g) > 8 else ''}  | {shape[:90]}")
        seen = {}
        for q in g:
            if q["nums"] in seen:
                problems.append(f"identical numbers {q['nums'] or '(none)'}: {where(seen[q['nums']])} and {where(q)}  | {shape[:90]}")
            seen.setdefault(q["nums"], q)
        if distinct < len(g):
            repeats += 1
        remove += len(g) - min(max_similar, distinct)        # kept: up to max_similar, never two with the same numbers
    return problems, over, repeats, remove


def check_sizes(classes, min_per_class):
    """Rule 9."""
    return [f"{name}: {n} live questions (min {min_per_class})" for name, n in classes if n < min_per_class]


def check_rows(qs, options):
    """Every live question: OPTIONS options and an answer index that points at one of them."""
    out = []
    for q in qs:
        o, a = q["o"], q["a"]
        if not isinstance(o, list) or len(o) != options:
            out.append(f"{where(q)}: {len(o) if isinstance(o, list) else 'no'} options (needs {options})  | {str(q['q'])[:70]}")
        elif not isinstance(a, int) or isinstance(a, bool) or not 0 <= a < len(o):
            out.append(f"{where(q)}: answer index {a!r} is not 0-{len(o) - 1}  | {str(q['q'])[:70]}")
    return out


def check_archive_refs(root, archive_dir, code_files):
    """No game file references a file under the archive folder (the folder name alone, as an exclusion, is allowed)."""
    rel = os.path.relpath(archive_dir, root).replace(os.sep, "/").strip("/")
    pattern = re.compile(re.escape(rel) + r"/[^\s\"'`)\]]+")
    out = []
    for spec in code_files:
        for path in sorted(glob.glob(os.path.join(root, spec))):
            with open(path, encoding="utf-8", errors="replace") as f:
                for n, line in enumerate(f, 1):
                    for m in pattern.finditer(line):
                        out.append(f"{os.path.relpath(path, root)} line {n}: {m.group(0)}")
    return out


def check_incoming(path, qs, archive, max_similar):
    """New questions against the live bank and the archive: repeats (same numbers) and near-duplicates (similar)."""
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    rows = d["q"] if isinstance(d, dict) else d
    texts = [r if isinstance(r, str) else r.get("question") or r.get("q") if isinstance(r, dict) else r[ROW_QUESTION] for r in rows if r]
    live, arch = defaultdict(list), defaultdict(list)
    for q in qs:
        live[q["shape"]].append(q)
    for x in archive:
        arch[similar_key(str(x["q"]))[0]].append(x)
    problems, notes, added = [], [], defaultdict(list)
    for k, text in enumerate(texts):
        shape, nums = similar_key(str(text))
        tag = f"incoming #{k + 1}"
        for q in live[shape] + added[shape]:
            (problems if q["nums"] == nums else notes).append(
                f"{tag} {'repeats (identical numbers)' if q['nums'] == nums else 'is similar to'} {q.get('where') or where(q)}  | {str(text)[:70]}")
        for x in arch[shape]:
            same = similar_key(str(x["q"]))[1] == nums
            (problems if same else notes).append(f"{tag} {'repeats' if same else 'is similar to'} archived {x['cls']} row {x['row']} "
                                                 f"(eligible after {x['eligible_after']})  | {str(text)[:70]}")
        if len(live[shape]) + len(added[shape]) + 1 > max_similar:
            problems.append(f"{tag} would make {len(live[shape]) + len(added[shape]) + 1} similar questions (max {max_similar})  | {str(text)[:70]}")
        added[shape].append(dict(nums=nums, where=tag))
    return problems, notes, len(texts)


# ---------------- report ----------------
def main_rows(argv=None):
    ap = argparse.ArgumentParser(description="Check a question bank against the owner's bank rules.")
    ap.add_argument("--root", default=ROOT, help="game folder (default: this game)")
    ap.add_argument("--data", default=None, help=f"data folder (default: ROOT/{DATA_DIR})")
    ap.add_argument("--archive", default=None, help=f"archive folder (default: ROOT/{ARCHIVE_DIR})")
    ap.add_argument("--max-similar", type=int, default=MAX_SIMILAR)
    ap.add_argument("--min-per-class", type=int, default=MIN_PER_CLASS)
    ap.add_argument("--options", type=int, default=OPTIONS)
    ap.add_argument("--incoming", default=None, help="a file of new questions to check against the bank and the archive")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")      # questions hold ⁻ ² √ and Bengali
    data =a.data or os.path.join(a.root, DATA_DIR)
    archive_dir = a.archive or os.path.join(a.root, ARCHIVE_DIR)
    classes, qs = load_bank(data)
    print(f"Bank: {data}\n  {len(qs):,} live questions in {len(classes)} classes: " + ", ".join(f"{c} {n:,}" for c, n in classes))
    sim, over, repeats, remove = check_similar(qs, a.max_similar)
    results = [
        (f"a) rule 7: at most {a.max_similar} similar per group, never two with identical numbers", sim,
         f"{over} groups over the limit, {repeats} groups with identical numbers, {remove:,} questions a cleanup would remove"),
        (f"b) rule 9: at least {a.min_per_class} live questions per class", check_sizes(classes, a.min_per_class), ""),
        (f"c) {a.options} options and a valid answer index", check_rows(qs, a.options), ""),
        (f"d) archive ({os.path.relpath(archive_dir, a.root)}) not referenced by {', '.join(CODE_FILES)}",
         check_archive_refs(a.root, archive_dir, CODE_FILES), ""),
    ]
    if a.incoming:
        problems, notes, n = check_incoming(a.incoming, qs, load_archive(archive_dir), a.max_similar)
        results.append((f"e) incoming {os.path.basename(a.incoming)} ({n} questions): no repeats, no group over {a.max_similar}", problems,
                        f"{len(notes)} near-duplicates (similar, other numbers)" + "".join("\n      ~ " + x for x in notes[:SHOW])))
    failed = 0
    for title, problems, extra in results:
        print(f"{'FAIL' if problems else 'PASS'}  {title}: {len(problems)} problem{'s' * (len(problems) != 1)}" + (f"; {extra}" if extra else ""))
        for p in problems[:SHOW]:
            print("      - " + p)
        if len(problems) > SHOW:
            print(f"      ... and {len(problems) - SHOW} more")
        failed += bool(problems)
    print("ALL BANK RULES PASS" if not failed else f"{failed} RULE(S) BROKEN")
    return 1 if failed else 0


# =====================================================================================================================
# Hub extension (29-Nov-2026): the record format (id-based questions) and the NEET gate checks. Everything above this
# line is FAILSPAN's row-format checker unchanged (reached with --rows); everything below is new.
# =====================================================================================================================
# ---------------- record-format settings ----------------
HUB_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # this hub
GAME_FILE = "games/ecossynthetica.json"
ARCHIVE_DIRS = ["archive/neet"]       # removed questions (never shipped); every *.json in them, if the folder exists
HOLDING_DIRS = ["holding/neet"]       # questions waiting to go live; every *.json in them, if the folder exists
MIN_PER_TIER, MIN_PER_CHIP = 100, 30
NEAR, NEAR_SUBJECT = 0.8, "Biology"   # wording check: at least 80% of words shared (Jaccard), a flag only
_WORDS = re.compile(r"[^\W\d_]+")    # the same word pattern as FAILSPAN's tools/export_bank.py NEAR
TEXT_ONLY = re.compile(r"\b((?<!significant )figure|diagram|shown|structure of|label)", re.I)   # not "significant figures"
BENGALI_FIELDS = ("bn", "q_bn")       # a question has Bengali when one of these is present and not empty
REQUIRED = ("topic", "chip", "tier", "source", "licence")
MBBS_TIER, MBBS_REQUIRED = "mbbs", ("reviewer", "review_date")
EXCLUDED = "mappings/neet-excluded-{quarter}.json"   # archived ids: skipped for live counts, still "used" (game config "excluded" overrides)
# Reviewed-distinct allow-list (release 3b, 01-Dec-2026): groups that similar_key() flags but a person reviewed as
# distinct questions. A group is exempt from the similar limit and the identical-numbers rule only while its live ids
# are exactly a listed set (a new, held or incoming question in the same shape ends the exemption). It is never
# trusted silently: every run prints how many questions it exempts, and an id that is not live, an id in two groups,
# a group of more than one similar shape, or a group without reason, reviewer or review_date fails the gate. The
# archive-repeat check is never exempted. Game config "reviewedDistinct" overrides the path.
REVIEWED = "review/neet-reviewed-distinct-{quarter}.json"
REVIEWED_REQUIRED = ("reason", "reviewer", "review_date")
# New batches (index phase 2, 01-Dec-2026; index decisions 1, 2, 4, 5 and 7). Published batches are
# banks/neet/<chip>-<class>/b<first>-<last>.json: a bank-wide block of BATCH_SIZE ids from FIRST_NEW_ID, never edited.
# They belong to no quarter (live in every quarter), in every tier with a bank file of their class (-<class>.json).
# holding/neet/b<first>-<last>.json is a block waiting for review (its ids count as used); banks/neet/void-ids.json
# lists dropped ids, never reused. A new-batch question carries its own source and licence (the bank-level provenance
# record covers only the legacy files) and has no text-only word. A published batch needs a passing review file
# review/batches/b<first>-<last>.json. While banks/, the void file and holding are absent nothing here changes a result
# or a printed line.
BANKS_DIRS = ["banks/neet"]
VOID_FILE = "banks/neet/void-ids.json"
REVIEW_DIR = "review/batches"
FIRST_NEW_ID, BATCH_SIZE = 30001, 100
BATCH_NAME = re.compile(r"^b(\d+)-(\d+)(?:\.json)?$")
FOLDER_NAME = re.compile(r"^([a-z0-9]+(?:-[a-z0-9]+)*)-(\d+)$")
REVIEW_REQUIRED = ("reviewer", "review_date", "result")


def _json(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def _records(d):
    """The question records of a bank, archive or holding file: a list, or {"questions": [...]}."""
    rows = d.get("questions", d.get("q", [])) if isinstance(d, dict) else d
    return [r for r in rows if isinstance(r, dict)]


def load_excluded(root, cfg, quarter):
    """The archived ids of a quarter (the exclusion list), or an empty set when there is none."""
    path = os.path.join(root, cfg.get("excluded", EXCLUDED).replace("{quarter}", quarter))
    if not os.path.exists(path):
        return set(), None
    d = _json(path)
    return set(d.get("ids", []) if isinstance(d, dict) else d), os.path.relpath(path, root)


def load_reviewed(root, cfg, quarter):
    """The reviewed-distinct groups of a quarter and the file's path, or ([], None) when there is no such file."""
    path = os.path.join(root, cfg.get("reviewedDistinct", REVIEWED).replace("{quarter}", quarter))
    if not os.path.exists(path):
        return [], None
    d = _json(path)
    return (d.get("groups", []) if isinstance(d, dict) else d), os.path.relpath(path, root)


def check_reviewed(groups, qs, holding, excluded=()):
    """The allow-list against the live bank. Returns (problems, exempt shapes, exempt question count). A listed group
    is exempt only when it is valid, its ids are one similar shape, the live questions of that shape are exactly its
    ids and no holding question has that shape."""
    live = {q["id"]: q for q in qs}
    by_shape, held = defaultdict(set), {x["shape"] for x in holding}
    for q in qs:
        by_shape[q["shape"]].add(q["id"])
    problems, exempt, count, owner = [], set(), 0, {}
    for k, g in enumerate(groups):
        if not isinstance(g, dict):
            problems.append(f"allow-listed entry #{k + 1} is not a group record")
            continue
        name, ids, bad = g.get("group") or f"#{k + 1}", g.get("ids"), False
        miss = [f for f in REVIEWED_REQUIRED if not g.get(f)]
        if miss:
            problems.append(f"allow-listed group {name}: missing {', '.join(miss)}")
            bad = True
        if not isinstance(ids, list) or len(ids) < 2 or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
            problems.append(f"allow-listed group {name}: ids must be a list of 2 or more integer ids")
            continue
        for i in ids:
            if i in owner:
                problems.append(f"allow-listed id {i} is in two groups: {owner[i]} and {name}")
                bad = True
            owner.setdefault(i, name)
            if i not in live:
                problems.append(f"allow-listed id {i} ({name}) is not live: {'excluded (archived)' if i in excluded else 'in no bank file'}")
                bad = True
        shapes = {live[i]["shape"] for i in ids if i in live}
        if len(shapes) > 1:
            problems.append(f"allow-listed group {name}: ids are not one similar shape ({len(shapes)} shapes)")
            bad = True
        if bad or not shapes:
            continue
        shape = shapes.pop()
        if by_shape[shape] == set(ids) and shape not in held:
            exempt.add(shape)
            count += len(ids)
    return problems, exempt, count


def load_records(root, game_file, quarter=None, exclude=True):
    """The live questions of the active quarter, as dicts with id, file, tier, subject, topic, chip, source, licence,
    q, o, a, shape, nums, bn, and the game config. tier = the first tier in config order that lists the file.
    Ids in the exclusion list are not live (left out of qs) but stay in `order`, so ids and order are still checked.
    cfg["_excluded"] holds the exclusion list, cfg["_excluded_found"] the excluded ids met in the bank files."""
    cfg = _json(os.path.join(root, game_file))
    quarter = quarter or _json(os.path.join(root, cfg.get("manifest", "manifest.json")))["activeQuarter"]
    excluded, cfg["_excluded_file"] = load_excluded(root, cfg, quarter) if exclude else (set(), None)
    cfg["_excluded"], cfg["_excluded_found"] = excluded, set()
    chip_map = _json(os.path.join(root, cfg["chipMap"]))
    prov_path = os.path.join(root, cfg["provenance"].replace("{quarter}", quarter))
    prov = _json(prov_path) if os.path.exists(prov_path) else {}
    prov_files = set(prov.get("files", []))
    tier_of, files = {}, []
    for t in cfg["tiers"]:
        for f in t.get("files", []):
            if f not in tier_of:
                tier_of[f] = t["key"]
                files.append(f)
    qs, order, sizes = [], [], {}
    for f in files:
        path = os.path.join(root, cfg["bankPath"].replace("{quarter}", quarter).replace("{file}", f))
        sizes[f] = os.path.getsize(path)
        ids = []
        for r in _records(_json(path)):
            ids.append(r.get("id"))
            if r.get("id") in excluded:
                cfg["_excluded_found"].add(r.get("id"))
                continue
            bank_prov = prov if f in prov_files else {}
            shape, nums = similar_key(str(r.get("q", "")))
            qs.append(dict(id=r.get("id"), file=f, tier=tier_of[f], subject=r.get("subject"), topic=r.get("topic"),
                           chip=(chip_map["map"].get(r.get("subject"), {}) or {}).get(r.get("topic")),
                           source=r.get("source") or bank_prov.get("source"), licence=r.get("licence") or bank_prov.get("licence"),
                           reviewer=r.get("reviewer"), review_date=r.get("review_date"),
                           q=r.get("q"), o=r.get("opts"), a=r.get("ans"), shape=shape, nums=nums,
                           bn=any(r.get(k) for k in BENGALI_FIELDS)))
        order.append((f, ids))
    for rel in batch_files(root, cfg.get("banksDirs", BANKS_DIRS)):      # new batches: live in every quarter
        folder = parse_folder(rel.split("/")[-2])
        tiers = class_tiers(cfg, folder[1]) if folder else []
        path = os.path.join(root, rel)
        sizes[rel] = os.path.getsize(path)
        ids = []
        for r in _records(_json(path)):
            ids.append(r.get("id"))
            if r.get("id") in excluded:
                cfg["_excluded_found"].add(r.get("id"))
                continue
            shape, nums = similar_key(str(r.get("q", "")))
            qs.append(dict(id=r.get("id"), file=rel, tier=tiers[0] if tiers else "batch", tiers=tiers, subject=r.get("subject"),
                           topic=r.get("topic"), chip=(chip_map["map"].get(r.get("subject"), {}) or {}).get(r.get("topic")),
                           source=r.get("source"), licence=r.get("licence"), reviewer=r.get("reviewer"),
                           review_date=r.get("review_date"), q=r.get("q"), o=r.get("opts"), a=r.get("ans"), shape=shape,
                           nums=nums, bn=any(r.get(k) for k in BENGALI_FIELDS)))
        order.append((rel, ids))
    return cfg, quarter, qs, order, sizes


# ---------------- new batches: names, folders, files (index phase 2) ----------------
def slug(chip):
    return re.sub(r"[^a-z0-9]+", "-", str(chip).lower()).strip("-")


def parse_folder(folder):
    """'botany-11' -> ('botany', 11); None when the name is not <chip>-<class>."""
    m = FOLDER_NAME.match(folder or "")
    return (m.group(1), int(m.group(2))) if m else None


def parse_block(name):
    """'b30001-30100' or 'b30001-30100.json' -> (30001, 30100); None when the name is not a block."""
    m = BATCH_NAME.match(os.path.basename(str(name or "")))
    return (int(m.group(1)), int(m.group(2))) if m else None


def block_name(first):
    return f"b{first}-{first + BATCH_SIZE - 1}"


def block_problems(name):
    b = parse_block(name)
    if not b:
        return [f"{name}: not a batch name b<first>-<last>"]
    if b[0] < FIRST_NEW_ID or (b[0] - FIRST_NEW_ID) % BATCH_SIZE or b[1] != b[0] + BATCH_SIZE - 1:
        return [f"{name}: a block is {BATCH_SIZE} ids starting at {FIRST_NEW_ID} plus a multiple of {BATCH_SIZE}"]
    return []


def class_tiers(cfg, cls):
    """The tiers a new batch of class cls belongs to: every tier with a bank file of that class (-<cls>.json)."""
    return [t["key"] for t in cfg["tiers"] if any(f.endswith(f"-{cls}.json") for f in t.get("files", []))]


def batch_files(root, dirs=None):
    """Published batch files (relative paths with /), in block order."""
    out = []
    for d in dirs or BANKS_DIRS:
        for path in glob.glob(os.path.join(root, d, "*", "b*.json")):
            out.append(os.path.relpath(path, root).replace(os.sep, "/"))
    return sorted(out, key=lambda p: (parse_block(p) or (0, 0), p))


def load_holding_docs(root, dirs):
    """(relative path, document) of every holding file; a plain list is read as {"questions": [...]}."""
    out = []
    for d in dirs:
        for path in sorted(glob.glob(os.path.join(root, d, "*.json"))):
            doc = _json(path)
            out.append((os.path.relpath(path, root).replace(os.sep, "/"), doc if isinstance(doc, dict) else {"questions": doc}))
    return out


def load_void(root, path=VOID_FILE):
    """The void ids (dropped, never reused) as a list of entries, or None when there is no void file."""
    p = os.path.join(root, path)
    if not os.path.exists(p):
        return None
    d = _json(p)
    return [x if isinstance(x, dict) else {"id": x} for x in (d.get("void", []) if isinstance(d, dict) else d)]


def load_review(root, name):
    """The review file of a batch (review/batches/<name>.json), or None."""
    p = os.path.join(root, REVIEW_DIR, os.path.basename(name).replace(".json", "") + ".json")
    return _json(p) if os.path.exists(p) else None


def review_problems(review, name):
    """A published batch needs a review file with reviewer, review_date and result 'pass'."""
    if review is None:
        return [f"{name}: published without its review file {REVIEW_DIR}/{name}.json"]
    out = [f"{name}: review file missing {k}" for k in REVIEW_REQUIRED if not review.get(k)]
    if review.get("result") and review.get("result") != "pass":
        out.append(f"{name}: review result is {review.get('result')!r}, not 'pass'")
    return out


def strict_problems(recs, cfg, chip_map, folder, label, options=OPTIONS):
    """What every new-batch question meets (incoming, holding, published): its folder's class and chip, a tier that
    offers the chip, the options and a valid answer, topic, its own source and licence, no text-only word."""
    pf = parse_folder(folder)
    if not pf:
        return [f"{label}: folder {folder!r} is not <chip>-<class>, e.g. botany-11"]
    cslug, cls = pf
    tiers = class_tiers(cfg, cls)
    out = [] if tiers else [f"{label}: class {cls} is in no tier"]
    offered = {slug(c) for t in cfg["tiers"] if t["key"] in tiers for c in t.get("chips", [])}
    if tiers and cslug not in offered:
        out.append(f"{label}: chip {cslug!r} is not offered by {', '.join(tiers)}")
    for r in recs:
        tag = f"{label} id {r.get('id')}"
        chip = (chip_map["map"].get(r.get("subject"), {}) or {}).get(r.get("topic"))
        miss = [k for k in ("topic", "source", "licence") if not r.get(k)] + ([] if chip else ["chip"])
        if miss:
            out.append(f"{tag}: missing {', '.join(miss)} (a new batch carries its own source and licence)  | {str(r.get('q'))[:60]}")
        elif slug(chip) != cslug:
            out.append(f"{tag}: chip {chip} does not match folder {folder}")
        if r.get("cls") != cls:
            out.append(f"{tag}: cls {r.get('cls')!r} does not match folder {folder}")
        o, a = r.get("opts"), r.get("ans")
        if not isinstance(o, list) or len(o) != options:
            out.append(f"{tag}: {len(o) if isinstance(o, list) else 'no'} options (needs {options})  | {str(r.get('q'))[:60]}")
        elif not isinstance(a, int) or isinstance(a, bool) or not 0 <= a < len(o):
            out.append(f"{tag}: answer index {a!r} is not 0-{len(o) - 1}")
        m = TEXT_ONLY.search(str(r.get("q", "")))
        if m:
            out.append(f"{tag}: text-only word '{m.group(1)}' (needs a figure the game cannot show)  | {str(r.get('q'))[:60]}")
    return out


def _vid(x):
    return x.get("id") if isinstance(x, dict) else x


def check_new_batches(root, cfg, chip_map, qs, archive, holding_docs, others, void, options=OPTIONS, banks_dirs=None):
    """Published batches, holding blocks and void ids: block names, no two blocks overlapping, ids inside their block,
    the strict question rules, a passing review file per published batch, ids unique across holding, and void ids
    used nowhere (not live, held, archived or in another quarter)."""
    out, blocks = [], {}

    def claim(name, label):
        b = parse_block(name)
        if b is None:
            return None
        for (f, l), other in blocks.items():
            if b[0] <= l and f <= b[1]:
                out.append(f"{label}: block {b[0]}-{b[1]} overlaps {other}")
        blocks[b] = label
        return b

    for rel in batch_files(root, banks_dirs):
        name = os.path.basename(rel)[:-5]
        recs = _records(_json(os.path.join(root, rel)))
        out += block_problems(name)
        b = claim(name, rel)
        if b:
            out += [f"{rel}: id {r.get('id')!r} is outside its block {b[0]}-{b[1]}" for r in recs
                    if not isinstance(r.get("id"), int) or not b[0] <= r["id"] <= b[1]]
        out += strict_problems(recs, cfg, chip_map, rel.split("/")[-2], rel, options)
        out += review_problems(load_review(root, name), name)
    held = {}
    for rel, doc in holding_docs:
        recs = _records(doc)
        name = os.path.basename(rel)[:-5]
        if parse_block(name) is None:
            out.append(f"{rel}: a holding file is a batch block named b<first>-<last>.json")
        else:
            out += block_problems(name)
            b = claim(name, rel)
            out += [f"{rel}: id {r.get('id')!r} is outside its block {b[0]}-{b[1]}" for r in recs
                    if not isinstance(r.get("id"), int) or not b[0] <= r["id"] <= b[1]]
            out += strict_problems(recs, cfg, chip_map, doc.get("folder"), rel, options)
        for r in recs:
            if r.get("id") in held:
                out.append(f"id {r.get('id')} is held twice: {held[r.get('id')]} and {rel}")
            held.setdefault(r.get("id"), rel)
    if void is not None:
        live = {q["id"]: q["file"] for q in qs}
        where = dict(live)
        where.update({x["id"]: f"archive {x['file']}" for x in archive})
        where.update({x["id"]: x["file"] for x in others})
        where.update({i: f"holding {p}" for i, p in held.items()})
        seen = set()
        for x in void:
            i = _vid(x)
            if not isinstance(i, int) or isinstance(i, bool) or i < FIRST_NEW_ID:
                out.append(f"void id {i!r}: void ids are integers from {FIRST_NEW_ID}")
            elif i in seen:
                out.append(f"void id {i} is listed twice")
            elif i in where:
                out.append(f"void id {i} is reused: {where[i]}")
            seen.add(i)
    return out


def check_incoming_batch(path, root, cfg, chip_map, qs, archive, holding, holding_docs, others, void, max_similar,
                         exempt=(), options=OPTIONS, banks_dirs=None):
    """A new batch on its way into holding or banks (tools/new_batch.py): a holding-format file {"batch", "folder",
    "questions"}. 1 to BATCH_SIZE questions with integer ids inside its own block, a block that overlaps no other
    held or published block, ids used nowhere else (live, archive, other holding, other quarters, void), the strict
    question rules, and no repeat or group over the limit with the bank, the archive and holding. The held copy of
    the same batch (same name) is the batch itself, not a reuse."""
    doc = _json(path)
    doc = doc if isinstance(doc, dict) else {"questions": doc}
    recs = _records(doc)
    name = str(doc.get("batch") or os.path.basename(path)).replace(".json", "")
    out = block_problems(name)
    if not 1 <= len(recs) <= BATCH_SIZE:
        out.append(f"incoming batch {name}: {len(recs)} questions (1 to {BATCH_SIZE})")
    b = parse_block(name)
    ids = [r.get("id") for r in recs]
    for i in ids:
        if not isinstance(i, int) or isinstance(i, bool) or (b and not b[0] <= i <= b[1]):
            out.append(f"incoming id {i!r} is not an integer inside block {name}")
    out += [f"incoming id {i} is used twice in the batch" for i in sorted({i for i in ids if ids.count(i) > 1}, key=str)]
    if b:
        for rel in batch_files(root, banks_dirs):
            o = parse_block(rel)
            if o and b[0] <= o[1] and o[0] <= b[1]:
                out.append(f"incoming batch {name} overlaps published {rel}")
        for rel, _ in holding_docs:
            o = parse_block(rel)
            if o and os.path.basename(rel)[:-5] != name and b[0] <= o[1] and o[0] <= b[1]:
                out.append(f"incoming batch {name} overlaps held {rel}")
    same = {rel for rel, _ in holding_docs if os.path.basename(rel)[:-5] == name}
    hold_other = [x for x in holding if x["file"].replace(os.sep, "/") not in same]
    used = {q["id"]: q["file"] for q in qs}
    used.update({x["id"]: f"archive {x['file']}" for x in archive})
    used.update({x["id"]: f"holding {x['file']}" for x in hold_other})
    used.update({x["id"]: x["file"] for x in others})
    used.update({_vid(x): "void" for x in (void or [])})
    out += [f"incoming id {i} is already used ({used[i]})" for i in ids if i in used]
    out += strict_problems(recs, cfg, chip_map, doc.get("folder"), "incoming", options)
    side = [dict(id=r.get("id"), q=r.get("q", ""), file=os.path.basename(path), tier="incoming",
                 shape=similar_key(str(r.get("q", "")))[0], nums=similar_key(str(r.get("q", "")))[1]) for r in recs]
    sim, _, _, _ = check_similar_records(qs, archive, hold_other + side, max_similar, exempt)
    out += [p for p in sim if "incoming id" in p]
    arch = {(x["shape"], x["nums"]): x for x in archive}
    out += [f"incoming id {x['id']} repeats archived id {arch[(x['shape'], x['nums'])]['id']} with identical numbers"
            for x in side if (x["shape"], x["nums"]) in arch]
    return out, len(recs), name


def batch_flags(qs, recs):
    """Ids of new questions in a wording flag (NEAR_SUBJECT, >= NEAR words shared) with the bank or each other: a
    person reviews every one of them before the batch is published."""
    side = [dict(id=r.get("id"), subject=r.get("subject"), q=r.get("q"), shape=similar_key(str(r.get("q", "")))[0]) for r in recs]
    new = {x["id"] for x in side}
    return sorted({q["id"] for p in flag_wording(qs + side, NEAR_SUBJECT, NEAR) for q in p if q["id"] in new})


def load_side(root, dirs):
    """Archive or holding questions: dicts with id, q, shape, nums, file (from every .json in the folders, if any)."""
    out = []
    for d in dirs:
        for path in sorted(glob.glob(os.path.join(root, d, "*.json"))):
            for r in _records(_json(path)):
                text = r.get("q") or r.get("question") or ""
                shape, nums = similar_key(str(text))
                out.append(dict(id=r.get("id"), q=text, shape=shape, nums=nums, file=os.path.relpath(path, root),
                                kept=r.get("kept") or []))
    return out


def other_quarters(root, cfg, quarter):
    """Questions of the other quarters (same bank files), so an id is never reused across rotations."""
    out = []
    files = {f for t in cfg["tiers"] for f in t.get("files", [])}
    for qdir in sorted(glob.glob(os.path.join(root, "batches", "*"))):
        q = os.path.basename(qdir)
        if q == quarter:
            continue
        for f in sorted(files):
            path = os.path.join(qdir, f)
            if os.path.exists(path):
                out += [dict(id=r.get("id"), q=r.get("q"), file=f"{q}/{f}") for r in _records(_json(path))]
    return out


def flat(text, n):
    return re.sub(r"\s+", " ", str(text))[:n]


def wid(q):
    return f"{q.get('tier', '?')} id {q.get('id')}"


# ---------------- record-format rules ----------------
def check_ids(qs, order, archive, holding, others, excluded=(), excluded_found=()):
    """Unique integer ids, each file in ascending id order, never reused (archive, holding, other quarters); every
    excluded id is in a bank file and in the archive (an exclusion never hides a question that was not archived)."""
    out, seen = [], {}
    arch_ids = {x["id"] for x in archive}
    for i in sorted(set(excluded) - set(excluded_found)):
        out.append(f"excluded id {i} is in no bank file")
    for i in sorted(set(excluded) - arch_ids):
        out.append(f"excluded id {i} is not in the archive")
    for q in qs:
        i = q["id"]
        if not isinstance(i, int) or isinstance(i, bool):
            out.append(f"{q['file']}: id {i!r} is not an integer  | {str(q['q'])[:70]}")
        elif i in seen:
            out.append(f"id {i} used twice: {seen[i]['file']} and {q['file']}")
        else:
            seen[i] = q
    for f, ids in order:
        ints = [i for i in ids if isinstance(i, int)]
        bad = next((k for k in range(1, len(ints)) if ints[k] <= ints[k - 1]), None)
        if bad is not None:
            out.append(f"{f}: ids not in ascending order at id {ints[bad]} (after {ints[bad - 1]}); new ids must be appended")
    for label, side in (("archive", archive), ("holding", holding)):
        for x in side:
            if x["id"] in seen:
                out.append(f"id {x['id']} reused: live in {seen[x['id']]['file']} and in {label} {x['file']}")
    for x in others:
        q = seen.get(x["id"])
        if q is not None and q["q"] != x["q"]:
            out.append(f"id {x['id']} reused: {q['file']} and {x['file']} hold different questions")
    return out


def check_options(qs, options):
    out = []
    for q in qs:
        o, a = q["o"], q["a"]
        if not isinstance(o, list) or len(o) != options:
            out.append(f"{wid(q)}: {len(o) if isinstance(o, list) else 'no'} options (needs {options})  | {str(q['q'])[:70]}")
        elif not isinstance(a, int) or isinstance(a, bool) or not 0 <= a < len(o):
            out.append(f"{wid(q)}: answer index {a!r} is not 0-{len(o) - 1}  | {str(q['q'])[:70]}")
    return out


def check_fields(qs, cfg):
    """topic, chip, tier, source, licence on every question (source/licence may come from the bank-level provenance
    record); the chip must be one the tier offers; reviewer and review_date on every MBBS question."""
    chips = {t["key"]: set(t.get("chips", [])) for t in cfg["tiers"]}
    out = []
    for q in qs:
        miss = [k for k in REQUIRED if not q.get(k)]
        if miss:
            out.append(f"{wid(q)}: missing {', '.join(miss)}  | {q.get('subject')} / {q.get('topic')}")
        elif chips.get(q["tier"]) and q["chip"] not in chips[q["tier"]]:
            out.append(f"{wid(q)}: chip {q['chip']} is not offered by tier {q['tier']}")
        if q["tier"] == MBBS_TIER:
            miss = [k for k in MBBS_REQUIRED if not q.get(k)]
            if miss:
                out.append(f"{wid(q)}: MBBS question missing {', '.join(miss)}")
    return out


def check_similar_records(qs, archive, holding, max_similar, exempt=()):
    """At most max_similar similar questions per group across the bank and holding (holding goes live later), never
    two with identical numbers, and no live question repeating an archived one. Returns (problems, groups over the
    limit, groups with identical numbers, ids a cleanup would remove: per group the first questions in id order
    are kept, up to max_similar with different numbers). Shapes in `exempt` (check_reviewed) skip the limit and the
    identical-numbers rule and add nothing to the removals, unless a holding or incoming question has that shape;
    the archive-repeat check is never exempted."""
    groups = defaultdict(list)
    for q in qs:
        groups[q["shape"]].append(q)
    hold, arch = defaultdict(list), defaultdict(list)
    for x in holding:
        hold[x["shape"]].append(x)
    for x in archive:
        arch[x["shape"]].append(x)
    problems, over, repeats, remove = [], 0, 0, []
    for shape in sorted(set(groups) | set(hold)):
        g = sorted(groups.get(shape, []), key=lambda q: (q["id"] if isinstance(q["id"], int) else 0))
        h = [dict(x, side=True, tier=x.get("tier") or "holding") for x in hold.get(shape, [])]
        if shape in exempt and not h:
            continue
        n = len(g) + len(h)
        if n > max_similar:
            over += 1
            names = [wid(q) for q in (g + h)[:8]]
            problems.append(f"{n} similar (max {max_similar}): {', '.join(names)}{' ...' if n > 8 else ''}  | {shape[:80]}")
        seen, kept, rep = {}, 0, False
        for q in g + h:
            if q["nums"] in seen:
                rep = True
                problems.append(f"identical numbers {q['nums'] or '(none)'}: {wid(seen[q['nums']])} and {wid(q)}  | {shape[:80]}")
                if not q.get("side"):
                    remove.append(q["id"])
                continue
            seen[q["nums"]] = q
            if not q.get("side"):
                if kept >= max_similar:
                    remove.append(q["id"])
                else:
                    kept += 1
        repeats += rep
    for q in qs:
        for x in arch.get(q["shape"], []):
            if x["nums"] == q["nums"] and q["id"] not in x.get("kept", []):   # kept = the twin it was archived for
                problems.append(f"{wid(q)} repeats archived id {x['id']} ({x['file']}) with identical numbers")
    return problems, over, repeats, remove


def flag_wording(qs, subject, near):
    """Pairs in one subject that share at least `near` of their words (Jaccard) but are not similar by similar_key().
    A flag for a person to look at, never a failure."""
    items = [(q, frozenset(_WORDS.findall(str(q["q"]).lower()))) for q in qs if q["subject"] == subject]
    by_word = defaultdict(list)
    for k, (q, w) in enumerate(items):
        for x in w:
            by_word[x].append(k)
    pairs = []
    for k, (q, w) in enumerate(items):
        if not w:
            continue
        cand = set()
        for x in w:
            if len(by_word[x]) < 400:              # rare words find the candidates; very common words add nothing
                cand.update(j for j in by_word[x] if j > k)
        for j in cand:
            q2, w2 = items[j]
            if w2 and len(w & w2) / len(w | w2) >= near and q["shape"] != q2["shape"]:
                pairs.append((q, q2))
    return pairs


def check_tier_sizes(cfg, qs, min_tier, min_chip):
    """Live questions per tier (a tier holds every question of its files) and per chip in it."""
    file_q = defaultdict(list)
    for q in qs:
        file_q[q["file"]].append(q)
    counts, out = [], []
    for t in cfg["tiers"]:
        if t.get("hidden") and not t.get("files"):
            continue
        tq = [q for f in t.get("files", []) for q in file_q.get(f, [])] + [q for q in qs if t["key"] in q.get("tiers", ())]
        per = {c: sum(1 for q in tq if q["chip"] == c) for c in t.get("chips", [])}
        counts.append((t["name"], len(tq), per))
        if len(tq) < min_tier:
            out.append(f"{t['name']}: {len(tq)} live questions (min {min_tier})")
        out += [f"{t['name']} / {c}: {n} live questions (min {min_chip})" for c, n in per.items() if n < min_chip]
    return counts, out


def check_shipped_size(cfg, sizes):
    limit = cfg.get("settings", {}).get("maxShippedBytes")
    total = sum(sizes.values())
    return total, ([f"{total:,} bytes shipped for the active quarter (max {limit:,})"] if limit and total > limit else [])


def check_incoming_records(path, qs, archive, holding, others, max_similar, exempt=(), void=()):
    """New id-based questions: new integer ids above every id ever used (void ids included), and no repeat / group
    over the limit."""
    new = _records(_json(path))
    used = [q["id"] for q in qs] + [x["id"] for x in archive + holding + others] + [_vid(x) for x in void or ()]
    top = max([i for i in used if isinstance(i, int)], default=0)
    problems = [f"incoming id {r.get('id')!r}: new ids must be integers above {top} (the highest id ever used)"
                for r in new if not isinstance(r.get("id"), int) or r["id"] <= top]
    side = [dict(id=r.get("id"), q=r.get("q", ""), file=os.path.basename(path), tier="incoming",
                 shape=similar_key(str(r.get("q", "")))[0], nums=similar_key(str(r.get("q", "")))[1]) for r in new]
    sim, _, _, _ = check_similar_records(qs, archive, holding + side, max_similar, exempt)
    problems += [p for p in sim if "incoming id" in p]
    arch = {(x["shape"], x["nums"]): x for x in archive}
    problems += [f"incoming id {x['id']} repeats archived id {arch[(x['shape'], x['nums'])]['id']} with identical numbers"
                 for x in side if (x["shape"], x["nums"]) in arch]
    return problems, len(new)


def main_records(a):
    root = a.root or HUB_ROOT
    cfg, quarter, qs, order, sizes = load_records(root, a.game, a.quarter)
    archive, holding = load_side(root, a.archive_dirs or ARCHIVE_DIRS), load_side(root, a.holding_dirs or HOLDING_DIRS)
    others = other_quarters(root, cfg, quarter)
    print(f"Bank: {cfg['game']} {cfg.get('bank', '')} quarter {quarter}: {len(qs):,} live questions in {len(order)} files; "
          f"archive {len(archive)}, holding {len(holding)}, other quarters {len(others):,}"
          + (f"; {len(cfg['_excluded']):,} archived ids excluded ({cfg['_excluded_file']})" if cfg["_excluded_file"] else ""))
    counts, size_problems = check_tier_sizes(cfg, qs, a.min_per_tier, a.min_per_chip)
    for name, n, per in counts:
        print(f"  {name}: {n:,}  (" + ", ".join(f"{c} {k:,}" for c, k in per.items()) + ")")
    banks_dirs = cfg.get("banksDirs", BANKS_DIRS)
    new_files = batch_files(root, banks_dirs)
    holding_docs = load_holding_docs(root, a.holding_dirs or HOLDING_DIRS)
    void = load_void(root, cfg.get("voidFile", VOID_FILE))
    new_present = bool(new_files or holding_docs or void is not None or a.incoming_batch)
    if new_present:
        print(f"  new batches: {len(new_files)} published ({sum(1 for q in qs if q['file'] in new_files):,} live), "
              f"holding {len(holding)} in {len(holding_docs)} file{'s' * (len(holding_docs) != 1)}, "
              f"void ids {len(void or [])}")
    total, ship = check_shipped_size(cfg, sizes)
    print(f"  shipped for {quarter}: {total:,} bytes in {len(sizes)} files")
    reviewed, reviewed_file = load_reviewed(root, cfg, quarter)
    allow, exempt, n_exempt = check_reviewed(reviewed, qs, holding, cfg["_excluded"])
    reviewed_file = reviewed_file or cfg.get("reviewedDistinct", REVIEWED).replace("{quarter}", quarter)
    print(f"EXEMPT  {n_exempt:,} question{'s' * (n_exempt != 1)} in {len(exempt)} group{'s' * (len(exempt) != 1)} "
          f"reviewed as distinct ({reviewed_file}" + (f", {len(reviewed)} listed)" if reviewed else ", no allow-list)"))
    sim, over, repeats, remove = check_similar_records(qs, archive, holding, a.max_similar, exempt)
    sim.sort(key=lambda p: not p.startswith("identical"))        # identical numbers first, then groups over the limit
    results = [
        ("ids: unique integers, files in ascending id order, never reused (archive, holding, other quarters)",
         check_ids(qs, order, archive, holding, others, cfg["_excluded"], cfg["_excluded_found"]), ""),
        (f"{a.options} options and a valid answer index", check_options(qs, a.options), ""),
        (f"required fields {', '.join(REQUIRED)}; reviewer and review_date for MBBS", check_fields(qs, cfg), ""),
        (f"similar: at most {a.max_similar} per group (bank + holding), never identical numbers, no repeat of the archive", sim,
         f"{over} groups over the limit, {repeats} groups with identical numbers, {len(remove):,} questions a cleanup would remove"),
        (f"allow-list {reviewed_file}: ids live, each in one group, one similar shape per group, reason, reviewer and review_date",
         allow, ""),
        (f"sizes: at least {a.min_per_tier} per tier and {a.min_per_chip} per chip", size_problems, ""),
        ("shipped size of the active quarter", ship, ""),
    ]
    if a.incoming:
        p, n = check_incoming_records(a.incoming, qs, archive, holding, others, a.max_similar, exempt, void)
        results.append((f"incoming {os.path.basename(a.incoming)} ({n} questions)", p, ""))
    chip_map = _json(os.path.join(root, cfg["chipMap"])) if new_present else None
    if new_present:
        results.append((f"new batches ({', '.join(banks_dirs)}, holding, void): blocks of {BATCH_SIZE} from {FIRST_NEW_ID}, "
                        "folder class and chip, own source and licence, no text-only word, a passing review file, "
                        "void ids never reused",
                        check_new_batches(root, cfg, chip_map, qs, archive, holding_docs, others, void, a.options, banks_dirs), ""))
    if a.incoming_batch:
        p, n, name = check_incoming_batch(a.incoming_batch, root, cfg, chip_map, qs, archive, holding, holding_docs, others,
                                          void, a.max_similar, exempt, a.options, banks_dirs)
        results.append((f"incoming batch {name} ({n} questions): new ids in its block, used nowhere, strict question rules, "
                        f"no repeat, no group over {a.max_similar}", p, ""))
    failed = 0
    for title, problems, extra in results:
        print(f"{'FAIL' if problems else 'PASS'}  {title}: {len(problems)} problem{'s' * (len(problems) != 1)}" + (f"; {extra}" if extra else ""))
        for p in problems[:a.show]:
            print("      - " + flat(p, 220))
        if len(problems) > a.show:
            print(f"      ... and {len(problems) - a.show} more (--show N lists more)")
        failed += bool(problems)
    # flags: shown for a person to look at, never a failure
    by_tier = defaultdict(int)
    for i in remove:
        by_tier[next(q["tier"] for q in qs if q["id"] == i)] += 1
    print(f"INFO  would remove {len(remove):,} of {len(qs):,} (" + ", ".join(f"{t} {n:,}" for t, n in sorted(by_tier.items())) + ")"
          + (": ids " + ", ".join(map(str, sorted(remove))) if a.list_removals else "; --list-removals prints every id"))
    pairs = flag_wording(qs, NEAR_SUBJECT, NEAR)
    print(f"FLAG  wording ({NEAR_SUBJECT}, >= {NEAR:.0%} words shared, not already similar): {len(pairs)} pairs, "
          f"{len({q['id'] for p in pairs for q in p})} questions")
    for q1, q2 in pairs[:a.show_flags]:
        print(f"      ~ id {q1['id']} / id {q2['id']}  | {flat(q1['q'], 70)}  ||  {flat(q2['q'], 70)}")
    nobn = [q for q in qs if not q["bn"]]
    print(f"FLAG  Bengali missing (not required): {len(nobn):,} of {len(qs):,}")
    txt = [q for q in qs if TEXT_ONLY.search(str(q["q"]))]
    per = defaultdict(int)
    for q in txt:
        per[TEXT_ONLY.search(str(q["q"])).group(1).lower()] += 1
    print(f"FLAG  text-only check (figure, diagram, shown, structure of, label): {len(txt)} questions ("
          + ", ".join(f"{k} {v}" for k, v in sorted(per.items())) + ")")
    for q in txt[:a.show_flags]:
        print(f"      ? {wid(q)}  | {flat(q['q'], 110)}")
    if a.incoming_batch:
        flagged = batch_flags(qs, _records(_json(a.incoming_batch)))
        print(f"FLAG  incoming batch wording ({NEAR_SUBJECT}, >= {NEAR:.0%} words shared): {len(flagged)} questions to review"
              + (": ids " + ", ".join(map(str, flagged)) if flagged else ""))
    print("ALL BANK RULES PASS" if not failed else f"{failed} RULE(S) BROKEN")
    return 1 if failed else 0


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if "--rows" in argv:                                   # FAILSPAN's row-format checker, unchanged
        return main_rows([x for x in argv if x != "--rows"])
    ap = argparse.ArgumentParser(description="Check an id-based question bank of this hub against the owner's gate rules. Read-only.")
    ap.add_argument("--root", default=None, help="hub folder (default: this hub)")
    ap.add_argument("--game", default=GAME_FILE, help=f"game config relative to the root (default {GAME_FILE})")
    ap.add_argument("--quarter", default=None, help="quarter to check (default: manifest.json activeQuarter)")
    ap.add_argument("--archive-dir", dest="archive_dirs", action="append", help=f"archive folder(s) (default {ARCHIVE_DIRS})")
    ap.add_argument("--holding-dir", dest="holding_dirs", action="append", help=f"holding folder(s) (default {HOLDING_DIRS})")
    ap.add_argument("--max-similar", type=int, default=MAX_SIMILAR)
    ap.add_argument("--min-per-tier", type=int, default=MIN_PER_TIER)
    ap.add_argument("--min-per-chip", type=int, default=MIN_PER_CHIP)
    ap.add_argument("--options", type=int, default=OPTIONS)
    ap.add_argument("--incoming", default=None, help="a file of new id-based questions to check")
    ap.add_argument("--incoming-batch", default=None,
                    help="a new batch in holding format {batch, folder, questions} (tools/new_batch.py): strict checks")
    ap.add_argument("--list-removals", action="store_true", help="print every id a cleanup would remove")
    ap.add_argument("--show", type=int, default=SHOW, help=f"problems listed per rule (default {SHOW})")
    ap.add_argument("--show-flags", type=int, default=10, help="examples shown per flag")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    return main_records(a)


if __name__ == "__main__":
    sys.exit(main())

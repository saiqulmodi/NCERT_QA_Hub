"""Checks new batches (index phase 2): python -B tests/batch.test.py

Every case runs on fixture hubs in a temp folder (deleted at the end). No real batch is published and no real question
is made. The real hub is only read.
- tools/new_batch.py hold: hands out the block from index/catalog.json nextId, runs the gate, writes holding with the
  review sample (10 random plus every wording-flagged one); a batch that breaks a rule is refused and nothing is
  written (similar, identical numbers, missing source and licence, 3 options, text-only word);
- publish: refused without a review file, with a sample or flagged id not checked, with an answer marked wrong, with
  result "fail"; with a passing review it writes banks/, records dropped and unfilled ids as void, removes holding;
- never overwrites: a second hold of a taken block and a second publish are refused, and the files keep their bytes;
- ids unique across legacy, batches, archive, holding and void (the gate fails each kind of reuse); a void id is never
  handed out again; a batch copied into banks/ without its review file fails the gate;
- a published batch must stay byte-identical to its first commit (fixture git repo: changed, uncommitted, deleted, and
  a void file that shrank all fail; the real hub passes);
- tools/build_index.py lists published batches, holding blocks and void ids from git's bytes;
- the real q1 gate gives exactly what the checker of commit 633cb86 (before phase 2) prints: 4,275 live, 21 exempt
  groups, ALL BANK RULES PASS.
"""
import contextlib, io, json, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(HERE, "tools"))
import check_bank as C  # noqa: E402
import new_batch as NB  # noqa: E402
import build_index as BI  # noqa: E402

fails = 0
def check(cond, msg, out=None):
    global fails
    if not cond:
        fails += 1
    print(("ok  " if cond else "FAIL"), msg)
    if not cond and out:
        print(out)

def run(fn, *argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = fn(list(argv))
    return code, out.getvalue()

GATE = ["--", "--min-per-tier", "1", "--min-per-chip", "1"]
PLANTS = ["mosses", "ferns", "cycads", "conifers", "liverworts", "hornworts", "horsetails", "gnetophytes", "kelps", "diatoms"]

def rec(i, text, topic="Plant Kingdom", cls=11, **kw):
    r = dict(id=i, cls=cls, subject="Biology", topic=topic, q=text, opts=["w", "x", "y", "z"], ans=1, why="")
    r.update(kw)
    return r

def new_rec(text, **kw):
    r = dict(cls=11, subject="Biology", topic="Plant Kingdom", q=text, opts=["w", "x", "y", "z"], ans=2, why="",
             source="fixture", licence="original content")
    r.update(kw)
    return r

def incoming_good():
    """12 new botany-11 questions: 10 plain ones and one pair the Biology wording check flags."""
    return ([new_rec(f"Which plant group includes {p}") for p in PLANTS]
            + [new_rec("Which of these statements about the nitrogen cycle in a pond ecosystem is correct"),
               new_rec("Which of these statements about the nitrogen cycle in a lake ecosystem is correct")])

def base():
    cfg = {"game": "fixture", "bank": "neet", "manifest": "manifest.json", "bankPath": "batches/{quarter}/{file}",
           "chipMap": "mappings/m.json", "provenance": "provenance/p-{quarter}.json", "settings": {"maxShippedBytes": 5242880},
           "tiers": [{"key": "neet11", "name": "NEET 11", "files": ["neet-biology-11.json"], "chips": ["Botany", "Zoology"]},
                     {"key": "neet12", "name": "NEET 12", "files": ["neet-biology-12.json"], "chips": ["Botany", "Zoology"]},
                     {"key": "neet", "name": "Full NEET", "files": ["neet-biology-11.json", "neet-biology-12.json"],
                      "chips": ["Botany", "Zoology"]}]}
    return {
        "manifest.json": {"activeQuarter": "q1", "quarters": ["q1"]},
        "games/g.json": cfg,
        "mappings/m.json": {"map": {"Biology": {"Plant Kingdom": "Botany", "Animal Kingdom": "Zoology"}}},
        "provenance/p-q1.json": {"files": ["neet-biology-11.json", "neet-biology-12.json"], "source": "fixture", "licence": "original content"},
        "batches/q1/neet-biology-11.json": [rec(1, "Name the pigment that traps light in leaves"),
                                             rec(2, "Which organ filters urea out of the blood", "Animal Kingdom")],
        "batches/q1/neet-biology-12.json": [rec(3, "Which hormone lowers blood sugar", "Animal Kingdom", 12),
                                             rec(4, "What is the female part of a flower called", cls=12)],
        "index/catalog.json": {"banks": {"neet": {"nextId": 30001}}},
    }

TMP = tempfile.mkdtemp(prefix="hubbatch-")
def hub(files=None, name="h"):
    root = os.path.join(TMP, name)
    shutil.rmtree(root, ignore_errors=True)
    for rel, data in (files or base()).items():
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, ensure_ascii=False)
    return root

def put(root, rel, data):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))
    return p

def read_bytes(p):
    with open(p, "rb") as f:
        return f.read()

def nb(root, *argv):
    return run(NB.main, "--root", root, "--game", "games/g.json", *argv)

def gate(root, *extra):
    return run(C.main, "--root", root, "--game", "games/g.json", "--min-per-tier", "1", "--min-per-chip", "1", "--show", "50", *extra)

def hold(root, recs, folder="botany-11"):
    inc = put(root + "-in", "incoming.json", recs)
    return nb(root, "hold", inc, "--folder", folder, *GATE)

def review(root, name, held, **kw):
    ids = sorted(set(held["sample"]) | set(held["flagged"]))
    r = dict(batch=name, reviewer="Owner", review_date="2026-12-01", checked=[{"id": i, "ok": True} for i in ids], dropped=[], result="pass")
    r.update(kw)
    put(root, f"review/batches/{name}.json", r)
    return r

def git(root, *args):
    return subprocess.run(["git", "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid", "-c", "core.autocrlf=false",
                           *args], cwd=root, capture_output=True, text=True)

try:
    HB, HOLD, NAME = "holding/neet/b30001-30100.json", None, "b30001-30100"
    PUB = "banks/neet/botany-11/b30001-30100.json"

    # ---- 1. hold: the next block, the gate, the review sample
    root = hub()
    code, out = gate(root)
    check(code == 0 and "ALL BANK RULES PASS" in out and "new batches" not in out, "fixture hub passes the gate; no new-batch line while there are none", out)
    code, out = hold(root, incoming_good())
    held = C._json(os.path.join(root, HB)) if os.path.exists(os.path.join(root, HB)) else {}
    ids = [r["id"] for r in held.get("questions", [])]
    check(code == 0 and ids == list(range(30001, 30013)) and held.get("block") == [30001, 30100] and held.get("folder") == "botany-11",
          "hold: 12 questions get ids 30001-30012 from catalog nextId, block 30001-30100, written to holding/neet/b30001-30100.json", out)
    check(len(held.get("sample", [])) == 10 and set(held["sample"]) <= set(ids) and held.get("flagged") == [30011, 30012] and held.get("gate") == "PASS",
          f"hold: review sample of 10 random ids and both wording-flagged ids {held.get('flagged')}")
    check(not os.path.exists(os.path.join(root, "banks")), "hold publishes nothing")
    code, out = gate(root)
    check(code == 0 and "holding 12 in 1 file" in out and "PASS  new batches" in out, "the gate passes with the held block (its ids count as used)", out)

    # ---- 2. a batch cannot be published without its review file, or with a review that does not pass
    code, out = nb(root, "publish", NAME, *GATE)
    check(code == 1 and "no review file review/batches/b30001-30100.json" in out and not os.path.exists(os.path.join(root, PUB)),
          "publish without review/batches/b30001-30100.json is refused; nothing published", out)
    r = review(root, NAME, held)
    r["checked"] = r["checked"][1:]
    put(root, f"review/batches/{NAME}.json", r)
    code, out = nb(root, "publish", NAME, *GATE)
    check(code == 1 and "not checked: ids" in out and not os.path.exists(os.path.join(root, PUB)), "a review that skips a sample or flagged id is refused", out)
    r = review(root, NAME, held)
    r["checked"][0]["ok"] = False
    put(root, f"review/batches/{NAME}.json", r)
    code, out = nb(root, "publish", NAME, *GATE)
    check(code == 1 and "sends the whole batch back" in out and not os.path.exists(os.path.join(root, PUB)), "one answer marked wrong sends the whole batch back", out)
    review(root, NAME, held, result="fail")
    code, out = nb(root, "publish", NAME, *GATE)
    check(code == 1 and "result 'fail'" in out and not os.path.exists(os.path.join(root, PUB)), "result 'fail' is refused", out)
    review(root, NAME, held, reviewer="")
    code, out = nb(root, "publish", NAME, *GATE)
    check(code == 1 and "missing reviewer" in out, "a review without reviewer is refused", out)

    # ---- 3. publish: banks/, void ids, holding removed
    review(root, NAME, held, dropped=[{"id": 30005, "reason": "two right answers"}])
    hold_bytes = read_bytes(os.path.join(root, HB))
    code, out = nb(root, "publish", NAME, *GATE)
    pub = C._json(os.path.join(root, PUB)) if os.path.exists(os.path.join(root, PUB)) else {}
    void = C.load_void(root) or []
    vids = [x["id"] for x in void]
    check(code == 0 and [q["id"] for q in pub.get("questions", [])] == [i for i in range(30001, 30013) if i != 30005]
          and pub.get("review") == f"review/batches/{NAME}.json", "publish writes banks/neet/botany-11/b30001-30100.json with 11 questions (30005 dropped)", out)
    check(vids == [30005] + list(range(30013, 30101)) and void[0]["reason"].startswith("dropped in review"),
          f"the dropped id and the 88 unfilled ids of the block are void ({len(vids)} ids)")
    check(not os.path.exists(os.path.join(root, HB)), "the holding file is removed after publishing")
    code, out = gate(root)
    check(code == 0 and "PASS  new batches" in out and "new batches: 1 published (11 live)" in out and "NEET 11: 13" in out and "Full NEET: 15" in out
          and "NEET 12: 2 " in out, "the gate passes; the batch is live in NEET 11 and Full NEET, not NEET 12", out)

    # ---- 4. never overwrites
    pub_bytes = read_bytes(os.path.join(root, PUB))
    put(root, HB, hold_bytes.decode("utf-8"))
    code, out = nb(root, "publish", NAME, *GATE)
    check(code == 1 and "never overwritten" in out and read_bytes(os.path.join(root, PUB)) == pub_bytes,
          "a second publish of the same batch is refused; the published file keeps its bytes", out)
    os.remove(os.path.join(root, HB))
    void_bytes = read_bytes(os.path.join(root, C.VOID_FILE))
    code, out = hold(root, incoming_good()[:2])
    check(code == 1 and "already taken by banks/neet/botany-11/b30001-30100.json" in out and read_bytes(os.path.join(root, PUB)) == pub_bytes
          and not os.path.exists(os.path.join(root, HB)), "hold of a block already published is refused (index out of date); nothing written", out)
    put(root, "index/catalog.json", {"banks": {"neet": {"nextId": 30101}}})
    code, out = hold(root, [new_rec("Which algae group forms giant underwater forests")])
    h2 = "holding/neet/b30101-30200.json"
    check(code == 0 and C._json(os.path.join(root, h2))["questions"][0]["id"] == 30101, "with nextId 30101 the next block starts at 30101 (void ids are never handed out)", out)
    h2_bytes = read_bytes(os.path.join(root, h2))
    code, out = hold(root, [new_rec("Which tissue carries water up a stem")])
    check(code == 1 and "already taken by holding/neet/b30101-30200.json" in out and read_bytes(os.path.join(root, h2)) == h2_bytes,
          "hold onto a held block is refused; the holding file keeps its bytes", out)
    check(read_bytes(os.path.join(root, C.VOID_FILE)) == void_bytes, "the void file is unchanged by refused runs")

    # ---- 5. ids unique across legacy, batches, archive, holding and void
    def gate_case(title, mutate, needle):
        r2 = os.path.join(TMP, "u")
        shutil.rmtree(r2, ignore_errors=True)
        shutil.copytree(root, r2)
        mutate(r2)
        code, out = gate(r2)
        check(code == 1 and needle in out, f"{title}: the gate fails ('{needle}')", out)
    def add_legacy(r2):
        p = os.path.join(r2, "batches/q1/neet-biology-11.json")
        put(r2, "batches/q1/neet-biology-11.json", C._json(p) + [rec(30002, "A legacy question with a new id")])
    gate_case("a legacy id equal to a batch id", add_legacy, "id 30002 used twice")
    gate_case("an archived id equal to a batch id", lambda r2: put(r2, "archive/neet/r.json", {"questions": [rec(30003, "An old question")]}),
              "id 30003 reused: live in banks/neet/botany-11/b30001-30100.json and in archive")
    gate_case("a held id equal to a batch id", lambda r2: put(r2, "holding/neet/b30001-30100.json",
              {"batch": NAME, "folder": "botany-11", "questions": [rec(30004, "Another held question", source="f", licence="f")]}),
              "id 30004 reused: live in banks/neet/botany-11/b30001-30100.json and in holding")
    gate_case("a void id equal to a batch id", lambda r2: put(r2, C.VOID_FILE, {"void": [{"id": 30006}]}), "void id 30006 is reused: banks/neet/botany-11/b30001-30100.json")
    gate_case("a void id equal to a held id", lambda r2: put(r2, C.VOID_FILE, {"void": [{"id": 30101}]}), "void id 30101 is reused: holding holding/neet/b30101-30200.json")
    gate_case("a published batch without its review file", lambda r2: os.remove(os.path.join(r2, f"review/batches/{NAME}.json")),
              "published without its review file")
    gate_case("a batch file outside its block", lambda r2: os.rename(os.path.join(r2, PUB), os.path.join(r2, "banks/neet/botany-11/b30201-30300.json")),
              "is outside its block 30201-30300")
    gate_case("a batch in a folder of another chip", lambda r2: os.rename(os.path.join(r2, "banks/neet/botany-11"), os.path.join(r2, "banks/neet/zoology-11")),
              "chip Botany does not match folder zoology-11")
    inc = put(root + "-in", "void-reuse.json", {"batch": NAME, "folder": "botany-11", "questions": [rec(30050, "A new question on void ground", source="f", licence="f")]})
    code, out = gate(root, "--incoming-batch", inc)
    check(code == 1 and "incoming id 30050 is already used (void)" in out and "overlaps published" in out, "an incoming batch on a void id is refused", out)

    # ---- 6. a fixture batch that breaks a rule is rejected by hold; nothing is written
    sim = lambda n: new_rec(f"A seed of {n} g falls from rest. Its weight in newtons is")
    bad = [("similar (3 in a group)", [sim(5), sim(20), sim(45)], "3 similar (max 2)"),
           ("identical numbers", [sim(5), sim(5)], "identical numbers"),
           ("missing source and licence", [new_rec("Which plant group bears naked seeds", source=None, licence=None)], "missing source, licence"),
           ("3 options", [new_rec("Which plant group bears naked seeds", opts=["a", "b", "c"])], "3 options (needs 4)"),
           ("text-only word", [new_rec("Name the part marked X in the diagram of a leaf")], "text-only word 'diagram'"),
           ("chip of another folder", [new_rec("Which phylum do sponges belong to", topic="Animal Kingdom")], "does not match folder botany-11"),
           ("class of another folder", [new_rec("Which plant group bears naked seeds", cls=12)], "cls 12 does not match folder botany-11"),
           ("repeat of an archived question", [new_rec("Name the pigment that traps light in leaves")], "repeats archived id 1")]
    for title, recs, needle in bad:
        r3 = hub(name="bad")
        if title.startswith("repeat"):
            put(r3, "archive/neet/r.json", {"questions": [rec(1, "Name the pigment that traps light in leaves")]})
            put(r3, "mappings/neet-excluded-q1.json", {"ids": [1]})
            put(r3, "games/g.json", dict(C._json(os.path.join(r3, "games/g.json")), excluded="mappings/neet-excluded-{quarter}.json"))
        code, out = hold(r3, recs)
        check(code == 1 and "the gate failed; nothing was written" in out and needle in out and not os.path.exists(os.path.join(r3, "holding")),
              f"rejected: {title} ('{needle}'); no holding file", out)
    r3 = hub(name="bad")
    code, out = hold(r3, [new_rec(f"Which plant group includes {p}{k}") for k in range(11) for p in PLANTS][:101])
    check(code == 1 and "a batch holds 1 to 100" in out, "rejected: more than 100 questions", out)
    code, out = hold(r3, [dict(new_rec("Which plant group bears naked seeds"), id=30007)])
    check(code == 1 and "the ids handed out are 30001" in out, "rejected: an incoming id that is not the one handed out", out)
    put(r3, "index/catalog.json", {"banks": {"neet": {"nextId": 30050}}})
    code, out = hold(r3, [new_rec("Which plant group bears naked seeds")])
    check(code == 1 and "does not start a block" in out, "rejected: a catalog nextId that does not start a block of 100", out)

    # ---- 7. published batches stay byte-identical to their first commit (fixture git repo)
    g = os.path.join(TMP, "git")
    shutil.copytree(root, g)
    git(g, "init", "-q")
    git(g, "add", "-A")
    git(g, "commit", "-q", "-m", "publish b30001-30100")
    check(NB.immutable_problems(g) == [], "fixture repo: the committed batch is unchanged")
    code, out = run(NB.main, "--root", g, "check")
    check(code == 0 and "published batches unchanged" in out, "new_batch.py check passes", out)
    raw = read_bytes(os.path.join(g, PUB))
    with open(os.path.join(g, PUB), "wb") as f:
        f.write(raw.replace(b"includes", b"Includes", 1))
    probs = NB.immutable_problems(g)
    check(any("uncommitted change" in p for p in probs), f"one changed byte, not committed, fails: {probs[:1]}")
    git(g, "commit", "-q", "-am", "edit a published batch")
    probs = NB.immutable_problems(g)
    check(any("changed since its first commit" in p for p in probs), f"the same change committed fails: {probs[:1]}")
    code, out = run(NB.main, "--root", g, "check")
    check(code == 1 and "PUBLISHED BATCH CHANGED" in out, "new_batch.py check fails on it", out)
    git(g, "rm", "-q", PUB)
    git(g, "commit", "-q", "-m", "delete a published batch")
    probs = NB.immutable_problems(g)
    check(any("no longer at that path" in p for p in probs), f"a deleted batch fails: {probs[:1]}")
    vd = C._json(os.path.join(g, C.VOID_FILE))
    vd["void"] = vd["void"][1:]
    put(g, C.VOID_FILE, vd)
    git(g, "commit", "-q", "-am", "shrink void")
    probs = NB.immutable_problems(g)
    check(any("removed or reordered void ids" in p for p in probs), "a void file that lost an id fails")
    check(NB.immutable_problems(HERE) == [], "real hub: no published batch has changed (none published yet)")

    # ---- 8. build_index lists published batches, holding blocks and void ids (fixture repo, git's bytes)
    g2 = os.path.join(TMP, "git2")
    shutil.copytree(root, g2)
    git(g2, "init", "-q")
    git(g2, "add", "-A")
    git(g2, "commit", "-q", "-m", "fixture")
    read = BI.git_reader(root=g2)
    cfg = C._json(os.path.join(g2, "games/g.json"))
    batches, brecs, blocks, hrecs, void = BI.new_banks(read, cfg, C._json(os.path.join(g2, "mappings/m.json")))
    b = batches[0] if batches else {}
    check(len(batches) == 1 and b["path"] == PUB and b["kind"] == "batch" and b["quarter"] is None and b["records"] == 11
          and b["block"] == [30001, 30100] and (b["idMin"], b["idMax"]) == (30001, 30012) and b["tiers"] == ["neet11", "neet"]
          and b["review"] == f"review/batches/{NAME}.json" and b["reviewer"] == "Owner" and b["reviewResult"] == "pass",
          "build_index: the published batch with block, ids, tiers and its review")
    check(len(blocks) == 1 and blocks[0]["path"] == h2 and blocks[0]["count"] == 1 and blocks[0]["block"] == [30101, 30200],
          "build_index: the holding block with its count")
    check([x["id"] for x in void] == [30005] + list(range(30013, 30101)), "build_index: the 89 void ids")
    fake = {"banks": {"neet": {"batches": [], "newBatches": batches, "archive": []}, "rows": {"batches": []}}}
    real_read = BI.git_reader()
    mixed = lambda p: read(p) if p.startswith(("banks/", "games/g", "mappings/m")) else real_read(p)
    BI.NEET_GAME, keep = "games/g.json", BI.NEET_GAME
    try:
        check(BI.verify(fake, mixed) == [], "build_index verify(): the listed batch matches git's bytes")
        flipped = lambda p: read(p).replace(b"includes", b"Includes", 1) if p == PUB else mixed(p)
        probs = BI.verify(fake, flipped)
        check(len(probs) == 1 and "sha256" in probs[0], f"build_index verify(): a flipped byte in the batch fails: {probs[:1]}")
    finally:
        BI.NEET_GAME = keep
    extra = {PUB, f"review/batches/{NAME}.json", C.VOID_FILE, h2}
    overlay = lambda p: read(p) if p in extra else real_read(p)
    overlay.listed = set(real_read.listed) | extra                 # the real hub's bytes plus the fixture batch, in memory only
    stub = lambda q: dict(result="PASS", summary="ALL BANK RULES PASS", exempt="stub", rules=[], reasons=[])
    cat = BI.build_catalog(overlay, "fixture", "2026-12-01", stub)
    md = BI.build_md(cat)
    ne, eco = cat["banks"]["neet"], {t["key"]: t for t in cat["games"]["ecossynthetica"]["quarters"]["q1"]["tiers"]}
    check([b["path"] for b in ne.get("newBatches", [])] == [PUB] and len(ne["batches"]) == 12 and ne["voidIds"][:2] == [30005, 30013]
          and len(ne["voidIds"]) == 89 and ne["holding"]["count"] == 1 and ne["holding"]["blocks"][0]["path"] == h2,
          "catalog: the batch under newBatches (legacy list unchanged), 89 void ids, the holding block")
    check(ne["idMaxEverUsed"] == 30101 and ne["nextId"] == 30201, f"catalog: idMaxEverUsed {ne['idMaxEverUsed']}, nextId {ne['nextId']} after the held block")
    check(eco["neet11"]["live"] == 2004 + 11 and eco["neet"]["live"] == 4275 + 11 and eco["neet12"]["live"] == 2271
          and eco["neet11"]["chips"]["Botany"]["live"] == 142 + 11 and eco["neet11"]["holding"] == 1 and eco["neet11"].get("newBatches") == [PUB]
          and ne["quarters"]["q1"]["live"] == 4275 + 11 and ne["quarters"]["q2"]["live"] == 6393 + 11,
          "catalog: the batch is live in NEET 11, Botany and Full NEET, in every quarter; the held question counts as holding")
    check("## New batches (append-only, belong to no quarter)" in md and f"`{PUB}`" in md and "pass by Owner on 2026-12-01" in md
          and "`holding/neet/b30101-30200.json`" in md and "Void ids (`banks/neet/void-ids.json`, never reused): 30005, 30013" in md,
          "INDEX.md: the new-batches section lists the batch with its review, the holding block and the void ids")

    # ---- 9. the real q1 gate is exactly what the checker before phase 2 printed
    old = os.path.join(TMP, "old", "tools")
    os.makedirs(old)
    for f in ("check_bank.py", "similar.py"):
        with open(os.path.join(old, f), "wb") as h:
            h.write(subprocess.run(["git", "show", f"633cb86:tools/{f}"], cwd=HERE, capture_output=True).stdout)
    # PYTHONHASHSEED fixed for both runs: the wording-flag examples are listed in an order that depends on string hashing
    # (the same in the checker before phase 2), so two runs of either checker can differ without one.
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8", PYTHONHASHSEED="0")
    before = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=HERE, capture_output=True, text=True).stdout
    for argv in ([], ["--quarter", "q2"], ["--list-removals", "--show", "200", "--show-flags", "200"]):
        o = subprocess.run([sys.executable, "-B", os.path.join(old, "check_bank.py"), "--root", HERE, *argv], capture_output=True, env=env).stdout
        n = subprocess.run([sys.executable, "-B", os.path.join(HERE, "tools", "check_bank.py"), *argv], capture_output=True, env=env).stdout
        check(o == n and len(n) > 1000, f"check_bank.py {' '.join(argv) or '(q1)'}: output byte-identical to commit 633cb86's checker ({len(n):,} bytes)")
    code, out = run(C.main)
    check(code == 0 and "4,275 live questions" in out and "EXEMPT  64 questions in 21 groups" in out and out.rstrip().endswith("ALL BANK RULES PASS")
          and "new batches" not in out, "real q1: 4,275 live, 21 exempt groups, ALL BANK RULES PASS")
    after = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=HERE, capture_output=True, text=True).stdout
    check(before == after and not any(os.path.exists(os.path.join(HERE, d)) for d in ("banks", "holding", "review/batches", "tools/__pycache__")),
          "the real hub is untouched: no banks/, holding/, review/batches/ or __pycache__")
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print(f"{fails} FAILED" if fails else "all batch checks pass")
sys.exit(1 if fails else 0)

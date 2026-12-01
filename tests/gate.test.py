"""Checks the hub's id-based gate in tools/check_bank.py: python tests/gate.test.py

Small fixture hubs (in a temp folder, deleted at the end) fail each check and pass once fixed, including an id reused
from the archive, and every way the reviewed-distinct allow-list can fail. Then the real q1 bank gives the numbers after
the Phase 1b and release 3b archives (4,275 live, 64 questions in 21 reviewed groups exempt, all rules pass) and the
checker leaves the hub untouched. The hub itself is never written to.
"""
import contextlib, copy, io, json, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(HERE, "tools"))
import check_bank as C  # noqa: E402

fails = 0
def check(cond, msg):
    global fails
    if not cond: fails += 1
    print(("ok  " if cond else "FAIL"), msg)

def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = C.main(list(argv))
    return code, out.getvalue()

CHIPS = ["Physics", "Biology", "Botany"]
TEXTS = ["Which force keeps a planet in its orbit around the sun", "What carries oxygen inside red blood cells",
         "Name the green pigment that traps light in leaves", "Which organ filters urea out of the blood",
         "What unit measures electric resistance", "Which gas do plants release during photosynthesis",
         "What is the powerhouse organelle of a cell", "Which vessel returns blood to the heart",
         "What property lets a spring return after stretching", "Which hormone lowers blood sugar"]

def rec(i, subject="Biology", topic="Ecosystem", text=None, **kw):
    r = dict(id=i, cls=11, subject=subject, topic=topic, q=text or TEXTS[(i - 1) % len(TEXTS)] + f" (case {chr(96 + i)})?",
             opts=["w", "x", "y", "z"], ans=1, why="")
    r.update(kw)
    return r

def base():
    """A passing fixture: tier t11 (a.json: physics + biology), tier t12 (b.json), hidden MBBS (m.json)."""
    return {
        "manifest.json": {"activeQuarter": "q1", "quarters": ["q1", "q2"]},
        "games/g.json": {"game": "fixture", "bank": "neet", "manifest": "manifest.json", "bankPath": "batches/{quarter}/{file}",
                         "chipMap": "mappings/m.json", "provenance": "provenance/p-{quarter}.json",
                         "settings": {"maxShippedBytes": 5242880},
                         "tiers": [{"key": "t11", "name": "T11", "files": ["a.json"], "chips": CHIPS},
                                   {"key": "t12", "name": "T12", "files": ["b.json"], "chips": ["Biology"]},
                                   {"key": "mbbs", "name": "MBBS", "hidden": True, "files": ["m.json"], "chips": ["Biology"]}]},
        "mappings/m.json": {"chips": CHIPS, "map": {"Physics": {"Waves": "Physics"},
                                                    "Biology": {"Ecosystem": "Biology", "Plant Kingdom": "Botany"}}},
        "provenance/p-q1.json": {"files": ["a.json", "b.json"], "source": "NEET_Data_Hub", "licence": "original content"},
        "batches/q1/a.json": [rec(1, "Physics", "Waves"), rec(2, "Physics", "Waves"), rec(3), rec(4, topic="Plant Kingdom")],
        "batches/q1/b.json": [rec(5), rec(6), rec(7)],
        "batches/q1/m.json": [rec(i, reviewer="Dr. R", review_date="2026-11-01", source="private", licence="CC BY 4.0") for i in (8, 9, 10)],
    }

TMP = tempfile.mkdtemp(prefix="hubgate-")
def gate(files, *extra, name="h"):
    root = os.path.join(TMP, name)
    shutil.rmtree(root, ignore_errors=True)
    for rel, data in files.items():
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    return run("--root", root, "--game", "games/g.json", "--min-per-tier", "3", "--min-per-chip", "1", "--show", "50", *extra)

def case(title, mutate, want_fail, needle, *extra):
    f = copy.deepcopy(base())
    mutate(f)
    code, out = gate(f, *extra)
    ok = (code == 1) == want_fail and (needle is None or needle in out)
    check(ok, f"{title}: {'fails' if want_fail else 'passes'}" + (f" ('{needle}')" if needle else ""))
    if not ok:
        print(out)
    return out

try:
    code, out = gate(base())
    check(code == 0 and "ALL BANK RULES PASS" in out, "the base fixture passes every rule")
    if code:
        print(out)

    # ids
    case("non-integer id", lambda f: f["batches/q1/a.json"][0].update(id="x1"), True, "is not an integer")
    case("id used twice", lambda f: f["batches/q1/b.json"].append(rec(1, text="Something else entirely here")), True, "id 1 used twice")
    case("file not in ascending id order", lambda f: f["batches/q1/b.json"].reverse(), True, "not in ascending order")
    case("id reused from the archive", lambda f: f.update({"archive/neet/removed.json": {"questions": [rec(3, text="An old removed question")]}}),
         True, "id 3 reused: live in a.json and in archive")
    case("id reused from holding", lambda f: f.update({"holding/neet/next.json": [rec(6, text="A waiting question")]}), True, "in holding")
    case("id reused in another quarter for another question", lambda f: f.update({"batches/q2/b.json": [rec(5, text="Different q2 question")]}),
         True, "hold different questions")
    case("same id, same question in another quarter", lambda f: f.update({"batches/q2/b.json": [rec(5)]}), False, None)
    # options
    case("3 options", lambda f: f["batches/q1/a.json"][0].update(opts=["a", "b", "c"]), True, "3 options (needs 4)")
    case("answer index out of range", lambda f: f["batches/q1/a.json"][0].update(ans=4), True, "answer index 4")
    case("answer index True", lambda f: f["batches/q1/a.json"][0].update(ans=True), True, "answer index True")
    # required fields
    case("no topic", lambda f: f["batches/q1/a.json"][2].pop("topic"), True, "missing topic, chip")
    case("topic not in the chip map", lambda f: f["batches/q1/a.json"][2].update(topic="Genetics"), True, "missing chip")
    case("no provenance and no own source/licence", lambda f: f.pop("provenance/p-q1.json"), True, "missing source, licence")
    def own(f):
        f.pop("provenance/p-q1.json")
        for k in ("a.json", "b.json"):
            for r in f[f"batches/q1/{k}"]:
                r.update(source="NEET_Data_Hub", licence="original content")
    case("own source and licence on every question, no provenance", own, False, None)
    case("chip not offered by its tier", lambda f: f["batches/q1/b.json"].append(rec(19, topic="Plant Kingdom")), True, "chip Botany is not offered by tier t12")
    # MBBS reviewer
    case("MBBS question without reviewer", lambda f: f["batches/q1/m.json"][0].pop("reviewer"), True, "MBBS question missing reviewer")
    case("MBBS question without review_date", lambda f: f["batches/q1/m.json"][0].pop("review_date"), True, "missing review_date")
    case("non-MBBS question without reviewer is fine", lambda f: None, False, None)
    # similar
    sim = lambda n: f"A body falls {n} m from rest. Its speed at the ground is"
    case("2 similar, other numbers", lambda f: f["batches/q1/b.json"].extend([rec(19, text=sim(5)), rec(20, text=sim(20))]), False, None)
    case("3 similar", lambda f: f["batches/q1/b.json"].extend([rec(19, text=sim(5)), rec(20, text=sim(20)), rec(21, text=sim(45))]),
         True, "3 similar (max 2)")
    case("identical numbers", lambda f: f["batches/q1/b.json"].extend([rec(19, text=sim(5)), rec(20, text=sim(5) + "?")]), True, "identical numbers ('5',)")
    case("similar across tiers count together", lambda f: (f["batches/q1/a.json"].append(rec(19, text=sim(5))),
         f["batches/q1/b.json"].extend([rec(20, text=sim(20)), rec(21, text=sim(45))])), True, "3 similar (max 2)")
    case("live question repeats an archived one", lambda f: (f["batches/q1/b.json"].append(rec(19, text=sim(5))),
         f.update({"archive/neet/r.json": {"questions": [rec(90, text=sim(5))]}})), True, "repeats archived id 90")
    case("archived question with other numbers is fine", lambda f: (f["batches/q1/b.json"].append(rec(19, text=sim(5))),
         f.update({"archive/neet/r.json": {"questions": [rec(90, text=sim(80))]}})), False, None)
    case("holding makes a group of 3", lambda f: (f["batches/q1/b.json"].extend([rec(19, text=sim(5)), rec(20, text=sim(20))]),
         f.update({"holding/neet/h.json": [rec(91, text=sim(45))]})), True, "holding id 91")
    out = case("cleanup count", lambda f: f["batches/q1/b.json"].extend([rec(19 + k, text=sim(5 * (k + 1))) for k in range(5)]), True,
               "3 questions a cleanup would remove")
    check("would remove 3 of 15" in out, "cleanup keeps the 2 lowest ids of a group of 5 and removes 3")
    # reviewed-distinct allow-list (release 3b)
    AL = "review/neet-reviewed-distinct-q1.json"
    three = lambda f: f["batches/q1/b.json"].extend([rec(19, text=sim(5)), rec(20, text=sim(20)), rec(21, text=sim(45))])
    grp = lambda name, ids, **kw: dict(dict(group=name, ids=ids, reason="distinct", reviewer="Owner", review_date="2026-12-01"), **kw)
    def listed(*groups, extra=None):
        def m(f):
            three(f)
            f[AL] = {"quarter": "q1", "groups": list(groups)}
            if extra:
                extra(f)
        return m
    out = case("no allow-list file", lambda f: None, False, "EXEMPT  0 questions in 0 groups")
    out = case("allow-listed group of 3 (exact live ids)", listed(grp("g1", [19, 20, 21])), False, "EXEMPT  3 questions in 1 group ")
    check("0 questions a cleanup would remove" in out and "would remove 0 of" in out, "allow-list: exempted ids are not counted as 'would remove'")
    case("allow-listed identical numbers", lambda f: (f["batches/q1/b.json"].extend([rec(19, text=sim(5)), rec(20, text=sim(5) + "?")]),
         f.update({AL: {"groups": [grp("g1", [19, 20])]}})), False, "EXEMPT  2 questions in 1 group ")
    out = case("allow-list: a 4th similar question joins the group", listed(grp("g1", [19, 20, 21]),
               extra=lambda f: f["batches/q1/b.json"].append(rec(22, text=sim(80)))), True, "4 similar (max 2)")
    check("EXEMPT  0 questions in 0 groups" in out, "allow-list: the exemption ends when the live ids are no longer exactly the listed set")
    case("allow-list: a holding question joins the group", listed(grp("g1", [19, 20, 21]),
         extra=lambda f: f.update({"holding/neet/h.json": [rec(91, text=sim(80))]})), True, "holding id 91")
    case("allow-listed id in no bank file", listed(grp("g1", [19, 20, 21, 99])), True, "allow-listed id 99 (g1) is not live: in no bank file")
    def archived30(f):
        f["batches/q1/b.json"].append(rec(30))
        f.update({"archive/neet/r.json": {"questions": [rec(30)]}, "mappings/neet-excluded-q1.json": {"ids": [30]}})
    case("allow-listed id archived and excluded", listed(grp("g1", [19, 20, 21, 30]), extra=archived30), True,
         "allow-listed id 30 (g1) is not live: excluded (archived)")
    case("allow-listed id in two groups", listed(grp("g1", [19, 20, 21]), grp("g2", [21, 20])), True, "allow-listed id 21 is in two groups: g1 and g2")
    case("allow-listed group of two similar shapes", listed(grp("g1", [19, 20, 21, 5])), True, "allow-listed group g1: ids are not one similar shape")
    for field in ("reason", "reviewer", "review_date"):
        g = grp("g1", [19, 20, 21]); g.pop(field)
        out = case(f"allow-listed group without {field}", listed(g), True, f"allow-listed group g1: missing {field}")
        check("3 similar (max 2)" in out, f"allow-list: a group without {field} is not exempt")
    case("allow-list never exempts the archive-repeat check", listed(grp("g1", [19, 20, 21]),
         extra=lambda f: f.update({"archive/neet/r.json": {"questions": [rec(90, text=sim(5))]}})), True, "repeats archived id 90")
    inc = os.path.join(TMP, "incoming-allow.json")
    with open(inc, "w", encoding="utf-8") as h:
        json.dump([rec(40, text=sim(80))], h)
    case("allow-list: an incoming question joins the group", listed(grp("g1", [19, 20, 21])), True, "incoming id 40", "--incoming", inc)
    # sizes
    case("tier below the minimum", lambda f: None, True, "T12: 3 live questions (min 4)", "--min-per-tier", "4")
    case("chip below the minimum", lambda f: None, True, "T11 / Botany: 1 live questions (min 2)", "--min-per-chip", "2")
    out = case("a tier lists a chip with no questions", lambda f: f["games/g.json"]["tiers"][1]["chips"].append("Zoology"), True,
               "T12 / Zoology: 0 live questions (min 1)")
    check("Traceback" not in out and "RULE(S) BROKEN" in out, "an empty listed chip is reported as a size failure, no crash")
    case("shipped size over the limit", lambda f: f["games/g.json"]["settings"].update(maxShippedBytes=100), True, "bytes shipped")
    # flags never fail
    out = case("Biology wording 80% shared is a flag", lambda f: f["batches/q1/b.json"].extend([
        rec(19, text="Which of these statements about the nitrogen cycle in a pond ecosystem is correct"),
        rec(20, text="Which of these statements about the nitrogen cycle in a lake ecosystem is correct")]), False, "FLAG  wording")
    check("1 pairs, 2 questions" in out, "wording flag: 1 pair, 2 questions")
    out = case("Bengali missing is a flag", lambda f: f["batches/q1/a.json"][0].update(bn={"q": "প্রশ্ন"}), False, "Bengali missing (not required): 9 of 10")
    out = case("text-only words are a flag", lambda f: (f["batches/q1/a.json"].append(rec(19, "Physics", "Waves", text="Study the diagram and name part X")),
               f["batches/q1/b.json"].append(rec(20, text="How many significant figures are in 0.050"))), False, "text-only check")
    check("diagram 1" in out and "figure" not in out.split("text-only check")[1].split("\n")[0].split(":")[1], "'diagram' flagged; 'significant figures' not")
    # incoming
    inc = os.path.join(TMP, "incoming.json")
    def incoming(rows):
        with open(inc, "w", encoding="utf-8") as f:
            json.dump(rows, f)
        return gate(base(), "--incoming", inc)
    code, out = incoming([rec(40, text="A brand new question about tides")])
    check(code == 0, "incoming: a new id above every id used passes")
    code, out = incoming([rec(4, text="A brand new question about tides")])
    check(code == 1 and "new ids must be integers above 10" in out, "incoming: an id not above the highest id ever used fails")
    f = base(); f["archive/neet/r.json"] = {"questions": [rec(30, text=sim(5))]}
    with open(inc, "w", encoding="utf-8") as h:
        json.dump([rec(31, text=sim(5))], h)
    code, out = gate(f, "--incoming", inc)
    check(code == 1 and "incoming id 31 repeats archived id 30" in out, "incoming: a repeat of an archived question fails")

    # the real q1 bank, read-only
    before = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=HERE, capture_output=True, text=True).stdout
    code, out = run()
    after = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=HERE, capture_output=True, text=True).stdout
    check(code == 0 and "4,275 live questions" in out and "2,121 archived ids excluded" in out and "0 questions a cleanup would remove" in out
          and "ALL BANK RULES PASS" in out, "real q1: 4,275 live (2,121 archived excluded), nothing a cleanup would remove, all rules pass")
    check("0 groups over the limit, 0 groups with identical numbers" in out and "EXEMPT  64 questions in 21 groups" in out and "PASS  allow-list" in out,
          "real q1: 64 questions in 21 reviewed groups exempt, 0 groups over the limit, 0 with identical numbers")
    check("PASS  ids" in out and "PASS  4 options" in out and "PASS  required fields" in out, "real q1: ids, options and required fields pass")
    check("PASS  sizes" in out and "NEET 11: 2,004  (Physics 640, Chemistry 447, Organic Chemistry 35, Botany 142, Zoology 740)" in out
          and "NEET 12: 2,271  (Physics 687, Chemistry 496, Organic Chemistry 240, Botany 637, Zoology 211)" in out and "Biology" not in out.split("PASS  ids")[0],
          "real q1: coaching split counts, no Biology chip, every chip >= 30 in every tier (sizes pass)")
    import json as _j
    cfg = _j.load(open(os.path.join(HERE, "games", "ecossynthetica.json"), encoding="utf-8"))
    cfg["tiers"][0]["chips"].append("Biology")
    root = os.path.join(TMP, "realbio")
    shutil.copytree(HERE, root, ignore=shutil.ignore_patterns(".git", "tests", "batches"))
    os.makedirs(os.path.join(root, "batches"))
    shutil.copytree(os.path.join(HERE, "batches", "q1"), os.path.join(root, "batches", "q1"))
    with open(os.path.join(root, "games", "ecossynthetica.json"), "w", encoding="utf-8") as h:
        _j.dump(cfg, h)
    code, out2 = run("--root", root)
    check(code == 1 and "NEET 11 / Biology: 0 live questions (min 30)" in out2, "real q1 with Biology listed again: fails 'NEET 11 / Biology: 0 live questions (min 30)'")
    check(before == after and not os.path.exists(os.path.join(HERE, "tools", "__pycache__")), "the checker wrote nothing to the hub")
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print(f"{fails} FAILED" if fails else "all gate checks pass")
sys.exit(1 if fails else 0)

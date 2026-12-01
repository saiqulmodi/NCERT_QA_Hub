"""Checks the duplicate archives and the exclusion list: python tests/archive.test.py

- each archive holds each archived question exactly as it is in the bank (plus group, kept, removed_on, eligible_after):
  Phase 1b (removed-2026-11-29.json, 2,116) and the owner's release 3b repeats (removed-2026-12-01.json, 5);
- the exclusion list is the Phase 1b ids, then the 3b ids appended; the checker's live pool is the bank minus exactly those;
- every Phase 1b question keeps a live twin with the same stem (capitals kept) and the same options; a twin archived
  later (13696, release 3b) is itself archived next to a live twin; every 3b question's kept twin is live, lower, same group;
- the groups still flagged are exactly the allow-list's groups, each inside one review-list group; with the allow-list
  the rule removes nothing more;
- an archived id cannot be reused, and a repeat of an archived question is caught (fixtures and the real hub);
- tools/archive_duplicates.py never overwrites. Temporary files go to a temp folder; the hub is never written to.
"""
import contextlib, copy, io, json, os, shutil, subprocess, sys, tempfile
from collections import defaultdict

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(HERE, "tools"))
import check_bank as C  # noqa: E402
import archive_duplicates as A  # noqa: E402

fails = 0
def check(cond, msg):
    global fails
    if not cond: fails += 1
    print(("ok  " if cond else "FAIL"), msg)

def run(mod, *argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = mod.main(list(argv))
    return code, out.getvalue()

J = lambda *p: json.load(open(os.path.join(HERE, *p), encoding="utf-8"))
arch = J("archive", "neet", "removed-2026-11-29.json")
arch3b = J("archive", "neet", "removed-2026-12-01.json")
excl = J("mappings", "neet-excluded-q1.json")
review = J("review", "neet-same-stem-q1.json")
allowed = J("review", "neet-reviewed-distinct-q1.json")
OWNER_3B = {28645: (13746, "q1-g0154"), 7886: (7850, "q1-g0059"), 13696: (13686, "q1-g0147"), 13724: (13660, "q1-g0147"),
            13708: (13656, "q1-g0152")}                                     # owner's decision, 01-Dec-2026 (release 3b)
bank = {r["id"]: r for f in J("games", "ecossynthetica.json")["tiers"][2]["files"] for r in J("batches", "q1", f)}
EXTRA = {"group", "kept", "removed_on", "eligible_after"}

# the archive file
qs = arch["questions"]
check(arch["removed_on"] == "2026-11-29" and arch["eligible_after"] == "2027-05-29", "archive: removed_on 2026-11-29, eligible_after 2027-05-29")
check(all(x["removed_on"] == "2026-11-29" and x["eligible_after"] == "2027-05-29" for x in qs), "every archived question carries both dates")
check(all({k: v for k, v in x.items() if k not in EXTRA} == bank[x["id"]] for x in qs), f"all {len(qs):,} archived questions are exactly as in the bank (id, cls, subject, topic, q, opts, ans, why)")
check(len({x["id"] for x in qs}) == len(qs), "no question archived twice")
q3 = arch3b["questions"]
check(arch3b["removed_on"] == "2026-12-01" and arch3b["eligible_after"] == "2027-05-29" and arch3b.get("reviewer") == "Saiqul (owner)",
      "3b archive: removed_on 2026-12-01, eligible_after 2027-05-29, reviewer Saiqul (owner)")
check(all(x["removed_on"] == "2026-12-01" and x["eligible_after"] == "2027-05-29" for x in q3), "every 3b question carries both dates")
check(all({k: v for k, v in x.items() if k not in EXTRA} == bank[x["id"]] for x in q3), f"all {len(q3)} 3b questions are exactly as in the bank")
check({x["id"]: (x["kept"], x["group"]) for x in q3} == {i: ([k], g) for i, (k, g) in OWNER_3B.items()},
      "3b archive = exactly the owner's 5 repeats, each with its kept twin and review group")
check(not {x["id"] for x in qs} & {x["id"] for x in q3}, "no question archived twice across the two archives")
check(excl["ids"] == sorted(x["id"] for x in qs) + [x["id"] for x in q3] and len(excl["ids"]) == len(set(excl["ids"])) == 2121,
      f"exclusion list = the 2,116 Phase 1b ids, then the 5 3b ids appended ({len(excl['ids']):,}, no id twice)")

# kept twins
ex = set(excl["ids"])
later = {x["id"]: x for x in q3}
ok_twins = all(len(x["kept"]) in (1, 2) and all(k in bank for k in x["kept"]) and any(k not in ex for k in x["kept"])
               and all(k not in ex or (k in later and later[k]["kept"][0] not in ex) for k in x["kept"]) for x in qs)
check(ok_twins, "every Phase 1b question names 1-2 kept ids, at least one live; a kept id not live was archived in 3b next to a live twin")
check([x["id"] for x in qs if any(k in ex for k in x["kept"])] == [13718], "only 13718 lost a kept twin (13696, archived in 3b); its twin 13686 is live")
ok3 = all(k not in ex and k < x["id"] and C.similar_key(bank[k]["q"])[0] == C.similar_key(x["q"])[0]
          and any({x["id"], k} <= set(g["ids"]) for g in review["groups"]) for x in q3 for k in x["kept"])
check(ok3, "every 3b question's kept twin is live, lower, the same similar shape, and in the same review-list group")
same = all(A.stem_case(bank[k]["q"]) == A.stem_case(x["q"]) and A.opts_shape(bank[k]["opts"]) == A.opts_shape(x["opts"]) for x in qs for k in x["kept"])
check(same, "every kept twin has the same stem (capitals kept) and the same options once numbers are replaced (bucket A)")
kept_nums = all(len({C.similar_key(bank[k]["q"])[1] for k in x["kept"]}) == len(x["kept"]) for x in qs)
check(kept_nums, "the 2 kept in a cluster never have identical numbers")
per_group = defaultdict(set)
for x in qs:
    per_group[(x["group"], tuple(x["kept"]))].add(x["id"])
check(all(min(k) < min(ids) for (g, k), ids in per_group.items()), "the lowest id of every cluster is kept (stable order)")

# the checker's live pool
cfg, quarter, live, order, sizes = C.load_records(HERE, C.GAME_FILE)
check({q["id"] for q in live} == set(bank) - ex and len(live) == len(bank) - len(ex), f"checker live pool = bank {len(bank):,} - archived {len(ex):,} = {len(live):,}")
_, _, full, _, _ = C.load_records(HERE, C.GAME_FILE, exclude=False)
check(len(full) == 6396, "without the exclusion list the checker still sees all 6,396 (bank files unchanged)")
code, out = run(C)
check(code == 0 and "4,275 live questions" in out and "PASS  ids" in out and "PASS  sizes" in out and "ALL BANK RULES PASS" in out,
      "real q1 after both archives: 4,275 live, every rule passes")
check("repeats archived" not in out, "no kept twin is flagged as repeating its own archived copy")

# remaining groups = allow-list, each inside one review-list group
side = C.load_side(HERE, C.ARCHIVE_DIRS)
sim, over, rep, remove = C.check_similar_records(live, side, [], 2)
groups = defaultdict(list)
for q in live:
    groups[q["shape"]].append(q["id"])
left = {tuple(sorted(g)) for g in groups.values() if len(g) > 2 or len({next(q["nums"] for q in live if q["id"] == i) for i in g}) < len(g)}
listed = {tuple(g["ids"]) for g in allowed["groups"]}
check(left == listed and len(left) == 21, f"the {len(left)} groups still flagged are exactly the {len(listed)} allow-listed groups")
check(all(any(set(g["ids"]) <= set(r["ids"]) for r in review["groups"]) for g in allowed["groups"]), "every allow-listed group lies inside one review-list group")
check(len(remove) == 33, f"without the allow-list the rule would still remove {len(remove)} (all in allow-listed groups)")
problems, exempt, n = C.check_reviewed(allowed["groups"], live, [], ex)
sim2, over2, rep2, remove2 = C.check_similar_records(live, side, [], 2, exempt)
check(not problems and n == 64 and len(exempt) == 21 and not sim2 and not remove2,
      "with the allow-list: 64 questions in 21 groups exempt, no similar problem, nothing to remove")
check(all(g["reviewer"] == "Saiqul (owner)" and g["review_date"] == "2026-12-01" and g["reason"] for g in allowed["groups"]),
      "every allow-listed group: reviewer Saiqul (owner), review_date 2026-12-01, a reason")

# fixtures: reuse and repeats
TMP = tempfile.mkdtemp(prefix="hubarch-")
def rec(i, text, **kw):
    r = dict(id=i, cls=11, subject="Physics", topic="Waves", q=text, opts=["1 m", "2 m", "3 m", "4 m"], ans=1, why="")
    r.update(kw)
    return r
T = lambda n: f"A wave has speed {n} m/s and frequency 2 Hz. Its wavelength is"
U = ["Which planet is the largest", "Which metal is liquid at room temperature", "Which gas is the most abundant in air",
     "Which organ pumps blood", "Which colour has the longest wavelength"]
def base():
    return {
        "manifest.json": {"activeQuarter": "q1"},
        "games/g.json": {"game": "fx", "manifest": "manifest.json", "bankPath": "batches/{quarter}/{file}", "chipMap": "m.json",
                         "provenance": "p.json", "settings": {},
                         "tiers": [{"key": "t", "name": "T", "files": ["a.json"], "chips": ["Physics"]}]},
        "m.json": {"chips": ["Physics"], "map": {"Physics": {"Waves": "Physics"}}},
        "p.json": {"files": ["a.json"], "source": "s", "licence": "l"},
        "batches/q1/a.json": [rec(1, T(4)), rec(2, T(8)), rec(3, T(6))] + [rec(4 + k, u) for k, u in enumerate(U)],
        "archive/neet/r.json": {"questions": [rec(3, T(6), kept=[1, 2])]},
        "mappings/neet-excluded-q1.json": {"ids": [3]},
    }
def gate(f, *extra):
    root = os.path.join(TMP, "h")
    shutil.rmtree(root, ignore_errors=True)
    for rel, d in f.items():
        p = os.path.join(root, rel); os.makedirs(os.path.dirname(p), exist_ok=True)
        json.dump(d, open(p, "w", encoding="utf-8"))
    return run(C, "--root", root, "--game", "games/g.json", "--min-per-tier", "1", "--min-per-chip", "1", "--show", "50", *extra)
try:
    code, out = gate(base())
    check(code == 0 and "7 live questions" in out and "1 archived ids excluded" in out, "fixture: the excluded id is left out of the live count (8 in the file, 7 live) and all rules pass")
    f = base(); f["mappings/neet-excluded-q1.json"] = {"ids": []}
    code, out = gate(f)
    check(code == 1 and "id 3 reused: live in a.json and in archive" in out, "an archived id that is live again (not excluded) fails as reused")
    f = base(); f["mappings/neet-excluded-q1.json"] = {"ids": [3, 5]}
    code, out = gate(f)
    check(code == 1 and "excluded id 5 is not in the archive" in out, "an excluded id that was never archived fails (no silent hiding)")
    f = base(); f["mappings/neet-excluded-q1.json"] = {"ids": [3, 99]}; f["archive/neet/r.json"]["questions"].append(rec(99, "Gone"))
    code, out = gate(f)
    check(code == 1 and "excluded id 99 is in no bank file" in out, "an excluded id missing from the bank fails")
    f = base(); f["batches/q1/a.json"][0]["q"] = T(9); f["batches/q1/a.json"].append(rec(20, T(6)))
    code, out = gate(f)
    check(code == 1 and "t id 20 repeats archived id 3" in out, "a live question (not a kept twin) repeating an archived one is flagged")
    inc = os.path.join(TMP, "inc.json")
    json.dump([rec(3, "A brand new question about tides")], open(inc, "w"))
    code, out = gate(base(), "--incoming", inc)
    check(code == 1 and "incoming id 3" in out, "incoming: an archived id cannot be reused")
    json.dump([rec(30, T(6))], open(inc, "w"))
    code, out = gate(base(), "--incoming", inc)
    check(code == 1 and "incoming id 30 repeats archived id 3" in out, "incoming: a repeat of an archived question is flagged")
    # the real hub
    a0 = qs[0]
    json.dump([dict(bank[a0["id"]])], open(inc, "w", encoding="utf-8"))
    code, out = run(C, "--incoming", inc)
    check(code == 1 and f"incoming id {a0['id']!r}: new ids must be integers above" in out, f"real hub: re-adding archived id {a0['id']} fails")
    json.dump([dict(bank[a0["id"]], id=99999)], open(inc, "w", encoding="utf-8"))
    code, out = run(C, "--incoming", inc)
    check(code == 1 and f"incoming id 99999 repeats archived id {a0['id']}" in out, "real hub: the archived question under a new id is caught as a repeat")
    # the archive tool never overwrites
    root = os.path.join(TMP, "copy")
    shutil.copytree(HERE, root, ignore=shutil.ignore_patterns(".git", "q2"))
    code, out = run(A, "--root", root)
    check(code == 0 and "Dry run only: nothing written" in out and "2,116 -> archived" in out, "archive tool dry run: 2,116 in bucket A, writes nothing")
    code, out = run(A, "--root", root, "--write")
    check(code == 1 and "refusing" in out, "archive tool --write refuses when the files exist")
finally:
    shutil.rmtree(TMP, ignore_errors=True)
check(not os.path.exists(os.path.join(HERE, "tools", "__pycache__")), "nothing written to the hub")
print(f"{fails} FAILED" if fails else "all archive checks pass")
sys.exit(1 if fails else 0)

"""Archive clear duplicates of the active quarter, conservatively (owner, Phase 1b, 29-Nov-2026).

    python tools/archive_duplicates.py            # dry run: prints the plan, writes nothing
    python tools/archive_duplicates.py --write    # writes the three new files below (never overwrites, never edits a bank file)

It looks at the groups the bank rule calls similar (similar_key() of tools/similar.py, exactly as tools/check_bank.py:
over 2 in a group, or two with identical numbers) and splits the questions the rule would remove into:
  A) clear duplicates: the same question text once numbers are replaced, with capitals KEPT, and the same four options
     once numbers are replaced (similar_key() shape of each option after a number in scientific notation, a × 10^b,
     counts as one number and spaces are dropped; compared as a sorted set, so option order does not matter). Within
     each such cluster at most 2 are kept and the rest are archived.
  B) same stem, different question: the stem matches under similar_key() but capitals differ (genetics crosses such
     as TT x tt / Tt x tt) or the options differ ("Which statement is correct" questions, statements in the options).
     These are distinct questions: not removed, listed for review.
Kept per cluster: the lowest id, then the question whose numbers differ from it in the most places (ties: lowest id),
never one with the same numbers as a kept one. Keeping low ids keeps the stable order.

Writes (with --write), all new files:
  archive/neet/removed-<date>.json        {"questions": [record exactly as in the bank + group, kept, removed_on, eligible_after]}
  mappings/neet-excluded-<quarter>.json   {"ids": [archived ids]}   (loader and checker skip these for live counts)
  review/neet-same-stem-<quarter>.json    bucket B groups: ids and a one-line note each
It refuses to write when a file already exists, or when a tier would drop below 100 or a chip below 30.
"""
import argparse, datetime, json, os, re, sys
from collections import defaultdict

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))
import check_bank as C  # noqa: E402
from similar import similar_key, _NUM, _SUP  # noqa: E402

LIMIT = 2


def stem_case(text):
    """similar_key()'s shape with capitals kept: TT x tt and Tt x tt stay different."""
    t = str(text).translate(_SUP)
    return re.sub(r"\s+", " ", _NUM.sub("#", t)).strip().rstrip("?.:!").strip()


_SCI = re.compile(r"(?:\d+(?:\.\d+)?\s*[×x]\s*)?10\s*\^\s*[-−]?\d+")


def opt_shape(o):
    """One option with every number replaced: a × 10^b is one number, spaces do not count ("1 : 1" = "1:1")."""
    return re.sub(r"\s+", "", similar_key(_SCI.sub("7", str(o)))[0])


def opts_shape(opts):
    return tuple(sorted(opt_shape(o) for o in (opts or [])))


def rule_removes(live):
    """What the bank rule would still remove from a group: in id order keep up to LIMIT with different numbers."""
    seen, kept, out = set(), 0, []
    for q in sorted(live, key=lambda q: q["id"]):
        if q["nums"] in seen or kept >= LIMIT:
            out.append(q)
        else:
            seen.add(q["nums"])
            kept += 1
    return out


def diff(a, b):
    return sum(1 for x, y in zip(a, b) if x != y) + abs(len(a) - len(b))


def keep_two(cluster):
    """The (up to) 2 kept of a cluster: lowest id, then the most different numbers; never two with the same numbers."""
    c = sorted(cluster, key=lambda q: q["id"])
    kept = [c[0]]
    rest = [q for q in c[1:] if q["nums"] != c[0]["nums"]]
    if rest and LIMIT > 1:
        kept.append(max(rest, key=lambda q: (diff(q["nums"], c[0]["nums"]), -q["id"])))
    return kept


def note_for(g):
    """One line for a bucket B group."""
    stems = {stem_case(q["q"]) for q in g}
    opts = {opts_shape(q["o"]) for q in g}
    parts = []
    if len(stems) > 1:
        genes = any("×" in str(q["q"]) for q in g)
        parts.append(f"{len(stems)} stems that differ only in capitals" + (" (genetic notation such as TT / Tt / tt)" if genes else ""))
    if len(opts) > 1:
        parts.append(f"{len(opts)} different option sets" + (" (statements are in the options)" if not any(q["nums"] for q in g) else ""))
    return "; ".join(parts) + ": distinct questions, not removed" if parts else "same stem and options: check by hand"


def plan(qs):
    groups = defaultdict(list)
    for q in qs:
        groups[q["shape"]].append(q)
    flagged = {s: g for s, g in groups.items() if len(g) > LIMIT or len({q["nums"] for q in g}) < len(g)}
    archive, review, rule_remove, gid = [], [], 0, 0
    for shape, g in sorted(flagged.items(), key=lambda kv: min(q["id"] for q in kv[1])):
        gid += 1
        name = f"q1-g{gid:04d}"
        rule_remove += len(g) - min(LIMIT, len({q["nums"] for q in g}))
        clusters = defaultdict(list)
        for q in g:
            clusters[(stem_case(q["q"]), opts_shape(q["o"]))].append(q)
        live = []
        for key, c in sorted(clusters.items(), key=lambda kv: min(q["id"] for q in kv[1])):
            kept = keep_two(c)
            ids = [q["id"] for q in kept]
            live += kept
            archive += [dict(q=q, group=name, kept=ids) for q in c if q["id"] not in ids]
        live.sort(key=lambda q: q["id"])
        if len(live) > LIMIT or len({q["nums"] for q in live}) < len(live):
            review.append(dict(group=name, shape=shape, live=live, would_remove=len(rule_removes(live))))
    return flagged, archive, review, rule_remove


def counts(cfg, qs, drop):
    out = []
    by_file = defaultdict(list)
    for q in qs:
        if q["id"] not in drop:
            by_file[q["file"]].append(q)
    for t in cfg["tiers"]:
        if t.get("hidden") and not t.get("files"):
            continue
        tq = [q for f in t["files"] for q in by_file[f]]
        out.append((t["name"], len(tq), {c: sum(1 for q in tq if q["chip"] == c) for c in t["chips"]}))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", default=HERE)
    ap.add_argument("--game", default=C.GAME_FILE)
    ap.add_argument("--write", action="store_true", help="write the three new files (default: dry run)")
    ap.add_argument("--date", default="2026-11-29")
    ap.add_argument("--examples", type=int, default=10)
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cfg, quarter, qs, order, sizes = C.load_records(a.root, a.game, exclude=False)   # the whole bank, as shipped
    raw = {}
    for f, _ in order:
        for r in C._records(C._json(os.path.join(a.root, cfg["bankPath"].replace("{quarter}", quarter).replace("{file}", f)))):
            raw[r["id"]] = r
    flagged, archive, review, rule_remove = plan(qs)
    tier = {q["id"]: q["tier"] for q in qs}
    chip = {q["id"]: q["chip"] for q in qs}
    over = sum(1 for g in flagged.values() if len(g) > LIMIT)
    ident = [g for g in flagged.values() if len({q["nums"] for q in g}) < len(g)]
    b_total = sum(r["would_remove"] for r in review)
    flat = C.flat
    print(f"Dry run on {quarter}: {len(qs):,} questions; {len(flagged)} flagged groups ({over} over the limit, {len(ident)} with identical numbers)")
    print(f"The bank rule would remove {rule_remove:,}.")
    print(f"  A) clear duplicates (same stem with capitals kept + same options, numbers replaced): {len(archive):,} -> archived")
    print(f"  B) same stem, different question (capitals or options differ): {b_total:,} the rule would still remove -> not removed, "
          f"{len(review)} groups to review")
    for label, ids in (("A", [x["q"]["id"] for x in archive]), ("B", [q["id"] for r in review for q in rule_removes(r["live"])])):
        pt, pc = defaultdict(int), defaultdict(int)
        for i in ids:
            pt[tier[i]] += 1
            pc[(tier[i], chip[i])] += 1
        print(f"  {label} per tier: " + ", ".join(f"{t} {n:,}" for t, n in sorted(pt.items())))
        print(f"  {label} per chip: " + ", ".join(f"{t}/{c} {n:,}" for (t, c), n in sorted(pc.items())))
    print(f"\n10 examples of A (archived; kept twins in brackets):")
    step = max(1, len(archive) // a.examples)
    for x in archive[::step][:a.examples]:
        q = x["q"]
        print(f"  id {q['id']} [kept {', '.join(map(str, x['kept']))}]  {flat(q['q'], 80)}  | opts {flat(' / '.join(q['o']), 50)}")
    print(f"\n10 examples of B (kept, to review):")
    step = max(1, len(review) // a.examples)
    for r in review[::step][:a.examples]:
        print(f"  {r['group']} ids {', '.join(str(q['id']) for q in r['live'][:6])}{' ...' if len(r['live']) > 6 else ''}: {note_for(r['live'])}")
        print(f"      {flat(r['live'][0]['q'], 90)}")
    print(f"\nThe {len(ident)} identical-number groups:")
    arch_ids = {x["q"]["id"] for x in archive}
    for g in sorted(ident, key=lambda g: min(q["id"] for q in g)):
        seen = defaultdict(list)
        for q in g:
            seen[q["nums"]].append(q)
        for nums, qq in seen.items():
            if len(qq) < 2:
                continue
            same = len({(stem_case(q['q']), opts_shape(q['o'])) for q in qq}) == 1
            verdict = "REAL repeat" if same else "not a repeat"
            print(f"  ids {', '.join(str(q['id']) for q in qq)} numbers {nums or '(none)'}: {verdict}"
                  f" ({'same stem and options' if same else note_for(qq)}); archived here: {', '.join(str(q['id']) for q in qq if q['id'] in arch_ids) or 'none'}")
            for q in qq[:2]:
                print(f"      {q['id']}: {flat(q['q'], 90)} | {flat(' / '.join(q['o']), 60)}")
    before, after = counts(cfg, qs, set()), counts(cfg, qs, arch_ids)
    print("\nLive after archiving A (before -> after):")
    low = []
    for (name, n0, c0), (_, n1, c1) in zip(before, after):
        print(f"  {name}: {n0:,} -> {n1:,}  (" + ", ".join(f"{c} {c0[c]:,}->{c1[c]:,}" for c in c1) + ")")
        low += [f"{name} {n1}" for _ in [0] if n1 < C.MIN_PER_TIER] + [f"{name}/{c} {k}" for c, k in c1.items() if k < C.MIN_PER_CHIP]
    if low:
        print("STOP: would drop below the minimum: " + ", ".join(low) + ". Nothing written.")
        return 2
    if not a.write:
        print("\nDry run only: nothing written (use --write).")
        return 0
    eligible = (datetime.date.fromisoformat(a.date) + datetime.timedelta(days=181)).isoformat()   # 2026-11-29 -> 2027-05-29
    out = {
        os.path.join("archive", "neet", f"removed-{a.date}.json"): {
            "removed_on": a.date, "eligible_after": eligible, "quarter": quarter,
            "rule": "clear duplicates: same stem with capitals kept and same options once numbers are replaced (similar_key); "
                    "at most 2 kept per cluster (lowest id, then most different numbers)",
            "questions": [dict(raw[x["q"]["id"]], group=x["group"], kept=x["kept"], removed_on=a.date, eligible_after=eligible)
                          for x in sorted(archive, key=lambda x: x["q"]["id"])]},
        os.path.join("mappings", f"neet-excluded-{quarter}.json"): {
            "quarter": quarter, "note": f"archived ids (archive/neet/removed-{a.date}.json): not live, never reused",
            "ids": sorted(arch_ids)},
        os.path.join("review", f"neet-same-stem-{quarter}.json"): {
            "quarter": quarter, "note": "same stem under similar_key() but distinct questions (capitals or options differ); "
                                        "not removed, to be reviewed by hand",
            "groups": [dict(group=r["group"], ids=[q["id"] for q in r["live"]], note=note_for(r["live"]), stem=r["live"][0]["q"][:120])
                       for r in review]},
    }
    for rel in out:
        if os.path.exists(os.path.join(a.root, rel)):
            print(f"refusing: {rel} exists (this tool never overwrites)")
            return 1
    for rel, data in out.items():
        p = os.path.join(a.root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.write("\n")
        print(f"wrote {rel}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

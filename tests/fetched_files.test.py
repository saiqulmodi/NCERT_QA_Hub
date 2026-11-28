"""The files the games can fetch from this hub are unchanged: python tests/fetched_files.test.py

- manifest.json and every batches/* file is byte-identical to git HEAD (the bytes on disk, which a local hub serves,
  and git's own content hash, which GitHub Pages serves);
- the same against the commit before Phase 1a (BASE), when it is in the history;
- since BASE no existing file was modified, deleted or renamed (Phase 1a only adds files).
Read-only: it only runs git commands that read.
"""
import os, subprocess, sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "c377692"                      # last commit before Phase 1a (29-Nov-2026)

fails = 0
def check(cond, msg):
    global fails
    if not cond: fails += 1
    print(("ok  " if cond else "FAIL"), msg)

def git(*args, binary=False):
    r = subprocess.run(["git", *args], cwd=HERE, capture_output=True)
    return r.returncode, (r.stdout if binary else r.stdout.decode("utf-8", "replace"))

code, out = git("ls-tree", "-r", "--name-only", "HEAD")
fetched = [p for p in out.split("\n") if p == "manifest.json" or p.startswith("batches/")]
check(code == 0 and "manifest.json" in fetched and len(fetched) >= 31, f"{len(fetched)} fetched files tracked at HEAD (manifest.json + batches/*)")

has_base = git("cat-file", "-e", BASE + "^{commit}")[0] == 0
AUTOCRLF = git("config", "core.autocrlf")[1].strip() == "true"
crlf = set()
for ref in ["HEAD"] + ([BASE] if has_base else []):
    bad_bytes, bad_hash = [], []
    for p in fetched:
        _, blob = git("show", f"{ref}:{p}", binary=True)
        with open(os.path.join(HERE, p), "rb") as f:
            disk = f.read()
        if disk != blob:
            if AUTOCRLF and disk == blob.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"):
                crlf.add(p)           # git's own checkout conversion (core.autocrlf=true), not an edit
            else:
                bad_bytes.append(p)
        if git("hash-object", p)[1].strip() != git("rev-parse", f"{ref}:{p}")[1].strip():
            bad_hash.append(p)
    check(not bad_bytes, f"bytes on disk identical to {ref} for all {len(fetched)} files" + (f": differ {bad_bytes[:5]}" if bad_bytes else ""))
    check(not bad_hash, f"git content hash identical to {ref} for all {len(fetched)} files" + (f": differ {bad_hash[:5]}" if bad_hash else ""))
if crlf:
    print(f"     note: {sorted(crlf)} differ on disk only by the CRLF line endings git wrote at checkout (core.autocrlf=true)")
if not has_base:
    print(f"ok   (commit {BASE} not in this history; compared with HEAD only)")
else:
    _, changed = git("diff", "--name-status", "--diff-filter=MDRT", BASE, "--")
    check(changed.strip() == "", f"no existing file modified, deleted or renamed since {BASE}" + (f":\n{changed}" if changed.strip() else ""))
    _, added = git("diff", "--name-status", "--diff-filter=A", BASE, "HEAD", "--")
    print(f"     added since {BASE} (committed): {len(added.split()) // 2} files")

print(f"{fails} FAILED" if fails else "fetched files unchanged")
sys.exit(1 if fails else 0)

// Fails if the hub copies of FAILSPAN's js/unlock.js and tools/similar.py drift: node tests/drift.test.js
// Each copy is FAILSPAN's file with a version header in front (ending with HUB-COPY-END). The body must
//  1) match the sha256 written in the header (works without FAILSPAN on disk), and
//  2) be byte-identical to FAILSPAN's file when the FAILSPAN folder is next to this hub (../FAILSPAN).
// Line endings are compared as LF, so a Windows checkout (core.autocrlf) does not count as drift.
const fs = require("fs"), path = require("path"), crypto = require("crypto");
const R = path.join(__dirname, ".."), FS = process.env.FAILSPAN_DIR || path.join(R, "..", "FAILSPAN");
let fails = 0;
const check = (cond, msg) => { if (!cond) { fails++; console.log("FAIL", msg); } else console.log("ok  ", msg); };
const lf = b => b.toString("utf8").replace(/\r\n/g, "\n");
const sha = s => crypto.createHash("sha256").update(s, "utf8").digest("hex");

for (const rel of ["js/unlock.js", "tools/similar.py"]) {
  const text = lf(fs.readFileSync(path.join(R, rel)));
  const end = text.indexOf("HUB-COPY-END");
  check(end > 0, `${rel}: has a version header`);
  if (end < 0) continue;
  const head = text.slice(0, text.indexOf("\n", end) + 1), body = text.slice(head.length);
  const ver = (head.match(/HUB COPY v(\d+) of FAILSPAN (\S+)/) || []), want = (head.match(/sha256 ([0-9a-f]{64})/) || [])[1];
  check(ver[1] && ver[2] === rel, `${rel}: header names version v${ver[1]} and FAILSPAN ${ver[2]}`);
  check(want && sha(body) === want, `${rel}: body matches the sha256 in its header`);
  const src = path.join(FS, rel);
  if (fs.existsSync(src)) {
    const theirs = lf(fs.readFileSync(src));
    check(body === theirs, `${rel}: byte-identical to FAILSPAN's ${src}` + (body === theirs ? "" : " (FAILSPAN changed it: recopy, raise the version)"));
  } else {
    console.log(`ok   ${rel}: FAILSPAN folder not found at ${FS}; checked against the header sha256 only`);
  }
}
// the hub's checker uses the copied similar_key(), not a variant
const cb = fs.readFileSync(path.join(R, "tools/check_bank.py"), "utf8");
check(/from similar import similar_key/.test(cb) && !/def similar_key/.test(cb), "tools/check_bank.py imports similar_key from tools/similar.py and defines none of its own");
console.log(fails ? `${fails} FAILED` : "no drift");
process.exit(fails ? 1 : 0);

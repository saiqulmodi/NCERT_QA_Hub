// Runs every hub test suite and prints a total: node tests/run_all.js   (same style as FAILSPAN's tests/run_all.js)
const { spawnSync } = require("child_process"), path = require("path");
const T = path.join(__dirname);
const SUITES = [
  ["node", ["drift.test.js"]], ["node", ["unlock.test.js"]], ["node", ["loader.test.js"]],
  ["python", ["gate.test.py"]], ["python", ["archive.test.py"]], ["python", ["fetched_files.test.py"]],
  ["python", ["index.test.py"]],
  ["python", ["batch.test.py"]],
];
let bad = 0, ok = 0, fail = 0;
for (const [cmd, args] of SUITES) {
  const r = spawnSync(cmd, ["-X", "utf8"].filter(() => cmd === "python").concat(args.map(a => path.join(T, a))),
                      { encoding: "utf8", env: Object.assign({}, process.env, { PYTHONIOENCODING: "utf-8", PYTHONDONTWRITEBYTECODE: "1" }) });
  const out = (r.stdout || "") + (r.stderr || ""), n = re => (out.match(re) || []).length;
  const o = n(/^ok\b/gm), f = n(/^FAIL\b/gm);
  ok += o; fail += f;
  if (r.status !== 0) { bad++; console.log(out.split("\n").filter(l => /^FAIL|Error|error/.test(l)).slice(0, 20).join("\n")); }
  console.log(`${r.status === 0 ? "PASS" : "FAIL"}  ${args[0].padEnd(22)} ${o} ok, ${f} failed${r.status === 0 ? "" : ` (exit ${r.status})`}`);
}
console.log(`\n${bad ? `${bad} SUITE(S) FAILED` : "ALL SUITES PASS"}: ${ok} ok, ${fail} failed`);
process.exit(bad ? 1 : 0);

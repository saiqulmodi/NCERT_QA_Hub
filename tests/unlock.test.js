// Checks js/unlock.js (the byte-identical copy of FAILSPAN's) with an id-based pool built by js/neet-loader.js from
// the real q1 NEET bank and games/ecossynthetica.json: node tests/unlock.test.js
const fs = require("fs"), path = require("path");
const U = require("../js/unlock.js"), L = require("../js/neet-loader.js");
const R = path.join(__dirname, "..");
const J = p => JSON.parse(fs.readFileSync(path.join(R, p), "utf8"));
let fails = 0;
const check = (cond, msg) => { if (!cond) { fails++; console.log("FAIL", msg); } else console.log("ok  ", msg); };

const cfg = J("games/ecossynthetica.json"), map = J("mappings/neet-topic-chip.json"), q = J("manifest.json").activeQuarter;
const files = {};
cfg.tiers.forEach(t => t.files.forEach(f => { files[f] = files[f] || J(`batches/${q}/${f}`); }));
const EX = J(`mappings/neet-excluded-${q}.json`);           // archived duplicates (Phase 1b): not live
const { levels: LV, pools } = L.buildAll(cfg, files, map, EX);
const fullPools = L.buildAll(cfg, files, map).pools;          // the bank as shipped, nothing excluded
const S = cfg.settings;
const idx = key => LV.findIndex(l => l.l === key);
const st = (s, key) => U.state(LV, s, idx(key));
const player = (startKey, doneN = {}) => { const s = { start: idx(startKey), doneN, unlock: null }; U.migrate(LV, s, false); return s; };

check(LV.map(l => l.name).join(" > ") === "NEET 11 > NEET 12 > Full NEET", "tier order: " + LV.map(l => `${l.name} (${l.n})`).join(" > ") + "; MBBS hidden");
check(U.DEMO === S.demo && U.STEP === S.step && U.FULL_AT === S.fullAt, `unlock.js DEMO/STEP/FULL_AT = config ${S.demo}/${S.step}/${S.fullAt}`);

// demo = first 10 live ids in the fixed order
let s = player("neet11");
for (const key of ["neet12", "neet"]) {
  const demo = U.pool(pools[key], st(s, key)), want = pools[key].map(x => x.i).sort((a, b) => a - b).slice(0, 10);
  check(demo.length === 10 && demo.map(x => x.i).join() === want.join(), `start NEET 11: ${key} demo = its 10 lowest live ids (${demo.map(x => x.i).join(",")})`);
}
check(st(s, "neet11").full && U.pool(pools.neet11, st(s, "neet11")).length === pools.neet11.length, "start NEET 11: NEET 11 fully open");

// 10 + 10 x floor(right / 10), full at 100 right in the previous tier
for (const [n, want] of [[0, 10], [9, 10], [10, 20], [19, 20], [55, 60], [99, 100], [100, "all"]]) {
  const o = st(player("neet11", { neet11: n }), "neet12");
  check(want === "all" ? o.full && U.pool(pools.neet12, o).length === pools.neet12.length
                       : !o.full && o.count === want && U.pool(pools.neet12, o).length === want,
    `NEET 11 has ${n} right -> NEET 12 opens ${want}`);
}
s = player("neet11", { neet11: 100, neet12: 30 });
check(st(s, "neet12").full && st(s, "neet").count === 40, "NEET 11 100 right -> NEET 12 full; NEET 12 30 right -> Full NEET opens 40");

// full at min(100, previous tier's live questions): a short previous tier
const short = [{ l: "a", n: 40 }, { l: "b", n: 500 }, { l: "c", n: 500 }];
const sp = (doneN) => { const x = { start: 0, doneN, unlock: null }; U.migrate(short, x, false); return x; };
check(U.state(short, sp({ a: 39 }), 1).count === 40 && !U.state(short, sp({ a: 39 }), 1).full, "previous tier has 40 live: 39 right -> 40 open");
check(U.state(short, sp({ a: 40 }), 1).full, "previous tier has 40 live: 40 right = min(100, 40) -> fully open");
check(U.fullAt(LV[idx("neet11")]) === 100, `NEET 11 has ${LV[idx("neet11")].n} live: full at min(100, ${LV[idx("neet11")].n}) = 100`);

// after the exclusion: the demo and opened batches are the first live ids in the same stable order
const ex = new Set(EX.ids);
for (const key of ["neet11", "neet12", "neet"]) {
  const want = fullPools[key].filter(x => !ex.has(x.i)).map(x => x.i);
  check(pools[key].map(x => x.i).join() === want.join() && LV[idx(key)].n === want.length,
    `${key}: live pool = the shipped order with the ${fullPools[key].length - want.length} archived ids taken out (${want.length} live)`);
}
s = player("neet11");
const demo12 = U.pool(pools.neet12, st(s, "neet12")).map(x => x.i);
check(demo12.join() === fullPools.neet12.map(x => x.i).filter(i => !ex.has(i)).slice(0, 10).join() && !demo12.some(i => ex.has(i)),
  `NEET 12 demo after exclusion = its first 10 live ids (${demo12.join(",")}), none archived`);
s = player("neet11", { neet11: 30 });
const open40 = U.pool(pools.neet12, st(s, "neet12"));
check(open40.length === 40 && open40.every((x, k) => k === 0 || open40[k - 1].i < x.i) && !open40.some(x => ex.has(x.i)),
  "30 right in NEET 11 -> NEET 12 opens its first 40 live ids, in id order, none archived");

// wrong answers open nothing; counts never go down
s = player("neet11", { neet11: 15 });
const before = JSON.stringify(s.unlock);
check(!U.update(LV, s) && JSON.stringify(s.unlock) === before && st(s, "neet12").count === 20, "wrong answers open nothing");
s = player("neet11");
let last = LV.map(() => 0), down = 0;
for (let k = 0; k < 400; k++) {
  const key = LV[Math.floor(Math.random() * LV.length)].l;
  s.doneN[key] = Math.max(0, (s.doneN[key] || 0) + Math.floor(Math.random() * 15) - 5);
  U.update(LV, s);
  const now = LV.map((l, j) => U.state(LV, s, j).full ? Infinity : U.state(LV, s, j).count);
  now.forEach((c, j) => { if (c < last[j]) down++; }); last = now;
}
check(down === 0, "open counts never go down (400 random steps, right counts going up and down)");
s = player("neet11", { neet11: 40 }); s.doneN = {};
check(st(s, "neet12").count === 50, "a saved count of 50 stays 50 when the right count is lost");

// opened batches keep their content when new ids are appended to a bank file
s = player("neet11", { neet11: 20 });
const opened = U.pool(pools.neet12, st(s, "neet12")).map(x => x.i).join();
const more = Object.assign({}, files);
more["neet-chemistry-12.json"] = files["neet-chemistry-12.json"].concat([{ id: 99001, cls: 12, subject: "Chemistry", topic: "Amines", q: "new", opts: ["a", "b", "c", "d"], ans: 0, why: "" }]);
const after = L.buildAll(cfg, more, map, EX);
check(U.pool(after.pools.neet12, U.state(after.levels, s, idx("neet12"))).map(x => x.i).join() === opened, "30 opened NEET 12 questions are the same ids after a new id is appended");

// permanentLock false (NEET): a tier below the start is open, not locked for good; unlock.js alone locks it
s = player("neet12", { neet12: 5 });
check(st(s, "neet11").locked, "unlock.js as it is (FAILSPAN rule): start NEET 12 -> NEET 11 locked");
const o = L.state(U, LV, s, idx("neet11"), S);
check(S.permanentLock === false && o.full && !o.locked && L.open(U, pools.neet11, o).length === pools.neet11.length,
  "permanentLock false: start NEET 12 -> NEET 11 open (loader state)");
check(L.state(U, LV, s, idx("neet"), S).count === 10, "permanentLock false changes nothing above the start (Full NEET demo 10)");

console.log(fails ? `${fails} FAILED` : "all unlock checks pass");
process.exit(fails ? 1 : 0);

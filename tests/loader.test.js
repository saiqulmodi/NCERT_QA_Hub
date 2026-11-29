// Checks js/neet-loader.js: record shape, chips, the stable per-tier order when ids are appended: node tests/loader.test.js
const fs = require("fs"), path = require("path");
const L = require("../js/neet-loader.js");
const R = path.join(__dirname, "..");
const J = p => JSON.parse(fs.readFileSync(path.join(R, p), "utf8"));
let fails = 0;
const check = (cond, msg) => { if (!cond) { fails++; console.log("FAIL", msg); } else console.log("ok  ", msg); };
const throws = f => { try { f(); return false; } catch (e) { return true; } };

const cfg = J("games/ecossynthetica.json"), map = J("mappings/neet-topic-chip.json"), quarter = J("manifest.json").activeQuarter;
const files = {};
cfg.tiers.forEach(t => t.files.forEach(f => { files[f] = files[f] || J(`batches/${quarter}/${f}`); }));
const all = L.buildAll(cfg, files, map);

// shape and content
const first = all.pools.neet11[0], raw = Object.values(files).flat().find(r => r.id === first.i);
check(Object.keys(first).join() === "i,s,q,o,a,e", "a question is {i, s, q, o, a, e}");
check(first.q === raw.q && first.o === raw.opts && first.a === raw.ans && first.e === raw.why, `id ${first.i}: q/o/a/e are the record's q/opts/ans/why`);
check(Object.values(all.pools).every(p => p.every(x => x.s && map.chips.includes(x.s))), "every q1 question gets a chip from the map");
check(all.tiers.every(t => all.pools[t.key].every(x => t.chips.includes(x.s))), "every question's chip is one its tier lists (5 chips, no Biology)");
check(all.tiers.every(t => t.chips.join() === "Physics,Chemistry,Organic Chemistry,Botany,Zoology"), "tiers list Physics, Chemistry, Organic Chemistry, Botany, Zoology");
const nb = all.pools.neet11.filter(x => x.s === "Botany").length, nz = all.pools.neet11.filter(x => x.s === "Zoology").length;
const mb = all.pools.neet12.filter(x => x.s === "Botany").length, mz = all.pools.neet12.filter(x => x.s === "Zoology").length;
check(nb === 142 && nz === 773 && mb === 696 && mz === 222, `coaching split: NEET 11 Botany ${nb}, Zoology ${nz}; NEET 12 Botany ${mb}, Zoology ${mz}`);
check(Object.values(all.pools).every(p => !p.some(x => x.s === "Biology")), "no question has the Biology chip");
// a config that still lists an empty chip loads normally (the gate, not the loader, fails it)
const withBio = JSON.parse(JSON.stringify(cfg)); withBio.tiers.forEach(t => t.chips.push("Biology"));
let wb = null;
check(!throws(() => { wb = L.buildAll(withBio, files, map); }) && wb.pools.neet11.length === all.pools.neet11.length && !L.chipCounts(wb.pools.neet11).Biology,
  "a config listing the empty Biology chip still loads; chipCounts has no Biology");
const bio = Object.values(files).flat().find(r => r.subject === "Biology" && r.topic === "Biomolecules");
const chem = Object.values(files).flat().find(r => r.subject === "Chemistry" && r.topic === "Biomolecules");
check(L.chipOf(bio, map) === "Zoology" && L.chipOf(chem, map) === "Organic Chemistry", "Biomolecules: Zoology in Biology, Organic Chemistry in Chemistry (keyed by subject)");
check(L.chipOf({ subject: "Biology", topic: "Unknown" }, map) === null, "an unmapped topic gives no chip (the gate reports it)");

// tiers
check(all.levels.map(l => l.l).join() === "neet11,neet12,neet" && !all.levels.some(l => l.l === "mbbs"), "levels: NEET 11, NEET 12, Full NEET; MBBS hidden");
check(all.pools.neet.length === all.pools.neet11.length + all.pools.neet12.length, `Full NEET = NEET 11 + NEET 12 (${all.pools.neet.length})`);

// stable order: ascending id = each file's own order
const asc = p => p.every((x, k) => k === 0 || p[k - 1].i < x.i);
check(Object.values(all.pools).every(asc), "every tier is in ascending id order");
check(Object.values(files).every(recs => recs.every((r, k) => k === 0 || recs[k - 1].id < r.id)), "every q1 bank file is already in ascending id order (= file order)");
const again = L.buildAll(cfg, JSON.parse(JSON.stringify(files)), map);
check(JSON.stringify(again.pools) === JSON.stringify(all.pools), "building twice gives the same order");

// appending new ids to any file only adds at the end of every tier that uses it
const top = Math.max(...Object.values(all.pools.neet).map(x => x.i));
const more = JSON.parse(JSON.stringify(files));
const add = (f, id, subject, topic) => more[f].push({ id, cls: 11, subject, topic, q: `new ${id}`, opts: ["a", "b", "c", "d"], ans: 1, why: "" });
add("neet-physics-11.json", top + 1, "Physics", "Waves");          // first file of NEET 11
add("neet-biology-11.json", top + 2, "Biology", "Plant Kingdom");  // last file of NEET 11
add("neet-chemistry-11.json", top + 3, "Chemistry", "Hydrocarbons"); // middle file
const b = L.buildAll(cfg, more, map);
for (const key of ["neet11", "neet"]) {
  const old = all.pools[key].map(x => x.i), now = b.pools[key].map(x => x.i);
  check(now.slice(0, old.length).join() === old.join() && now.slice(old.length).join() === [top + 1, top + 2, top + 3].join(),
    `${key}: ids appended to the first, middle and last file all land at the end, old order unchanged`);
}
check(b.pools.neet12.map(x => x.i).join() === all.pools.neet12.map(x => x.i).join(), "neet12 untouched by NEET 11 additions");
check(JSON.stringify(b.pools.neet11.slice(0, 10)) === JSON.stringify(all.pools.neet11.slice(0, 10)), "the 10-question demo has the same content after appending");

// errors and empty entries
const dup = JSON.parse(JSON.stringify(files)); dup["neet-biology-11.json"].push(dup["neet-physics-11.json"][0]);
check(throws(() => L.build(cfg.tiers[0], dup, map)), "an id twice in a tier is an error");
check(throws(() => L.build(cfg.tiers[0], { "neet-physics-11.json": [] }, map)), "a missing bank file is an error");
const holes = { "neet-physics-11.json": [null, files["neet-physics-11.json"][0], null], "neet-chemistry-11.json": [], "neet-biology-11.json": [] };
check(L.build(cfg.tiers[0], holes, map).length === 1, "empty entries are skipped");
const counts = L.chipCounts(all.pools.neet11);
check(Object.values(counts).reduce((x, y) => x + y, 0) === all.pools.neet11.length, "chipCounts adds up to the tier size");

// load() fetches the active quarter through a supplied fetch
(async () => {
  const seen = [];
  const got = await L.load("HUB", cfg, async url => { seen.push(url); return J(url.replace(/^HUB\//, "")); });
  const EX = J(`mappings/neet-excluded-${quarter}.json`), live = L.buildAll(cfg, files, map, EX);
  check(got.quarter === quarter && JSON.stringify(got.pools) === JSON.stringify(live.pools) && got.excluded.size === EX.ids.length,
    `load(): quarter ${got.quarter}, reads the exclusion list (${EX.ids.length} ids), same pools as buildAll with it`);
  // the exclusion list removes exactly the archived ids
  const ex = new Set(EX.ids);
  for (const key of Object.keys(all.pools)) {
    const gone = all.pools[key].filter(x => !live.pools[key].some(y => y.i === x.i)).map(x => x.i);
    check(gone.every(i => ex.has(i)) && gone.length === all.pools[key].filter(x => ex.has(x.i)).length && live.pools[key].every(x => !ex.has(x.i)),
      `${key}: exclusion removes exactly its ${gone.length} archived ids, nothing else (${live.pools[key].length} live)`);
    check(live.pools[key].map(x => x.i).join() === all.pools[key].filter(x => !ex.has(x.i)).map(x => x.i).join(), `${key}: live order = shipped order minus archived`);
  }
  const top2 = Math.max(...all.pools.neet.map(x => x.i)), more2 = JSON.parse(JSON.stringify(files));
  more2["neet-physics-12.json"].push({ id: top2 + 1, cls: 12, subject: "Physics", topic: "Atoms", q: "new", opts: ["a", "b", "c", "d"], ans: 0, why: "" });
  const b2 = L.buildAll(cfg, more2, map, EX);
  check(b2.pools.neet12.slice(0, -1).map(x => x.i).join() === live.pools.neet12.map(x => x.i).join() && b2.pools.neet12.at(-1).i === top2 + 1,
    "with the exclusion: a new id is appended at the end, the live order before it unchanged");
  const none = await L.load("HUB", Object.assign({}, cfg, { excluded: "mappings/none-{quarter}.json" }), async url => {
    if (url.includes("none-")) throw new Error("404"); return J(url.replace(/^HUB\//, "")); });
  check(none.excluded.size === 0 && JSON.stringify(none.pools) === JSON.stringify(all.pools), "load(): no exclusion list published -> nothing excluded");
  check(seen.includes(`HUB/batches/${quarter}/neet-biology-12.json`) && seen.filter(u => u.includes("/batches/")).length === 6,
    "load(): fetches each of the 6 bank files once, from the active quarter only");
  console.log(fails ? `${fails} FAILED` : "all loader checks pass");
  process.exit(fails ? 1 : 0);
})();

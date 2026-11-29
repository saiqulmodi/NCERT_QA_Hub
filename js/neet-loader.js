/* Id-based NEET loader (hub Phase 1a, 29-Nov-2026). Pure functions, no page needed, so tests/loader.test.js checks the
 * same code a game will run. Same style as js/unlock.js (a byte-identical copy of FAILSPAN's), which it feeds.
 *
 * - A game config (games/ecossynthetica.json) lists tiers in order; each tier names its bank files.
 * - Every hub record {id, cls, subject, topic, q, opts, ans, why} becomes {i: id, s: chip, q, o, a, e}. The chip comes
 *   from mappings/neet-topic-chip.json by the record's subject and topic; the record itself is never changed.
 * - Stable per-tier order: ascending id. Every source file is in id order and new questions always get a new, higher
 *   id (tools/check_bank.py enforces both), so this is the fixed order of the source files and a new id can only ever
 *   land at the end. The 10-question demo and every opened batch therefore never change content.
 * - levels() gives js/unlock.js its class list ({l, name, n}); state() is unlock.js's state() plus the NEET setting
 *   permanentLock: false, under which a tier below the starting tier is open instead of locked for good.
 * - Exclusion list (Phase 1b): ids in mappings/neet-excluded-<quarter>.json were archived as duplicates. They are left
 *   out of every pool (the bank files are not edited), so the rest keep their order; the ids are never reused.
 */
(function (root) {
  "use strict";
  const VERSION = 1;

  // the chip of a hub record, or null when its subject/topic is not in the map
  function chipOf(rec, chipMap) {
    const m = (chipMap && chipMap.map) || chipMap || {};
    return (m[rec.subject] && m[rec.subject][rec.topic]) || null;
  }

  // one record in the game's shape
  const toQ = (rec, chipMap) => ({ i: rec.id, s: chipOf(rec, chipMap), q: rec.q, o: rec.opts, a: rec.ans, e: rec.why });

  // the exclusion list as a Set: accepts {ids: [...]}, an array, a Set, or nothing
  const excludedSet = x => x instanceof Set ? x : new Set(Array.isArray(x) ? x : (x && x.ids) || []);

  // the tier's questions in their fixed order. filesData: {fileName: [records]}. Empty entries and excluded (archived)
  // ids are skipped; an id that occurs twice is an error (ids are unique for good), as is a missing file.
  function build(tier, filesData, chipMap, excluded) {
    const seen = new Set(), out = [], skip = excludedSet(excluded);
    (tier.files || []).forEach(f => {
      const recs = filesData[f];
      if (!Array.isArray(recs)) throw new Error(`neet-loader: bank file ${f} missing for tier ${tier.key}`);
      recs.forEach(r => {
        if (!r) return;
        if (!Number.isInteger(r.id)) throw new Error(`neet-loader: ${f}: a question has no integer id`);
        if (seen.has(r.id)) throw new Error(`neet-loader: id ${r.id} occurs twice in tier ${tier.key}`);
        seen.add(r.id);
        if (!skip.has(r.id)) out.push(toQ(r, chipMap));
      });
    });
    return out.sort((x, y) => x.i - y.i);
  }

  // the visible tiers and their pools, in config order
  function buildAll(cfg, filesData, chipMap, excluded) {
    const tiers = cfg.tiers.filter(t => !t.hidden);
    const pools = {};
    const skip = excludedSet(excluded);
    tiers.forEach(t => { pools[t.key] = build(t, filesData, chipMap, skip); });
    return { tiers, pools, levels: tiers.map(t => ({ l: t.key, name: t.name, n: pools[t.key].length })) };
  }

  // unlock.js state(), with the game's permanentLock setting (true = unlock.js as it is)
  function state(U, levels, s, k, settings) {
    const st = U.state(levels, s, k);
    if (settings && settings.permanentLock === false && s.start >= 0 && k < s.start)
      return { full: true, count: levels[k].n, half: false, locked: false };
    return st;
  }

  // the open questions of tier k (unlock.js pool() works on positions in the fixed order)
  const open = (U, pool, st) => U.pool(pool, st);

  // count of questions per chip in a pool
  function chipCounts(pool) {
    const c = {};
    pool.forEach(q => { c[q.s] = (c[q.s] || 0) + 1; });
    return c;
  }

  // fetches the active quarter's files from the hub and builds everything. fetchJson(url) -> Promise<json>.
  // fetches the exclusion list of a quarter; none published yet = nothing excluded
  async function loadExcluded(base, cfg, quarter, fetchJson) {
    try { return excludedSet(await fetchJson(`${base}/${(cfg.excluded || "mappings/neet-excluded-{quarter}.json").replace("{quarter}", quarter)}`)); }
    catch (e) { return new Set(); }
  }

  async function load(base, cfg, fetchJson) {
    const manifest = await fetchJson(`${base}/${cfg.manifest || "manifest.json"}`);
    const quarter = manifest.activeQuarter;
    const chipMap = await fetchJson(`${base}/${cfg.chipMap}`);
    const files = [...new Set(cfg.tiers.filter(t => !t.hidden).flatMap(t => t.files))];
    const filesData = {};
    await Promise.all(files.map(async f => {
      filesData[f] = await fetchJson(`${base}/${cfg.bankPath.replace("{quarter}", quarter).replace("{file}", f)}`);
    }));
    const excluded = await loadExcluded(base, cfg, quarter, fetchJson);
    return Object.assign({ quarter, excluded }, buildAll(cfg, filesData, chipMap, excluded));
  }

  const api = { VERSION, chipOf, toQ, excludedSet, build, buildAll, state, open, chipCounts, loadExcluded, load };
  root.NeetLoader = api;
  if (typeof module !== "undefined") module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);

# Porting the FAILSPAN unlock and question-bank rules to BridgeWorks and EcosSynthetica (v2, 29-Nov-2026)

Owner decisions D1 to D8 are applied; each place they changed the text is marked **[D#]**.

## 1. The rules (as live in FAILSPAN `46c8a77`)

| # | Rule |
|---|---|
| R1 | **Starting class.** The player picks it once and it opens fully. Picking a class above the lowest shows a red warning, and the classes below it stay **locked for good**. This applies to FAILSPAN and BridgeWorks only. **EcosSynthetica NEET has no permanent lock.** |
| R2 | **Demo.** Every class above the start opens its first **10** questions in fixed order (row order, or id order for NEET), skipping empty rows. |
| R3 | **Open count** = 10 + 10 × floor(right in the previous class ÷ 10), never more than the class has. |
| R4 | **Full open** when right answers in the previous class reach **min(100, live questions in the previous class)**. |
| R5 | **Only distinct right answers count**, one bit per question. Wrong answers never count. |
| R6 | **Counts are never lowered.** `unlock.full` and `unlock.open` only go up. |
| R7 | **Two tabs never lower saved progress.** Before each write, the stored save is merged in, group by group (§3C). |
| R8 | **Order is random**, with nothing similar repeated within 10 questions. This holds across re-entry in the same tab. See §6 L8. |
| R9 | **Bank rule.** At most **2 similar** questions across the whole bank, and never two with identical numbers (`tools/similar.py`). |
| R10 | **Archive.** Removed questions go to an archive folder. New ids get `eligible_after`. The archive is never cached or shipped. |
| R11 | **Existing players keep everything they had open** (one-time migration, `unlock.half` kept). |
| R12 | **`?unlock` opens everything and saves nothing.** |
| R13 | **Minimum size.** At least **100 live questions per level** and **30 per chip** (chips are NEET only). |

## 2. Per-game settings

| | FAILSPAN | BridgeWorks | EcosSynthetica NEET |
|---|---|---|---|
| Levels in order | Class 8, 9, 10, 11, 12, BE (15), NIT (13), IIT (14), Expert Engineer (16) | same 9 levels and keys | NEET 11 → NEET 12 → Full NEET → MBBS (hidden) |
| Demo / step / full at | 10 / 10 / min(100, previous level live) | same | same |
| Permanent lock below start | yes | yes (**new**, see §5A) | **no** |
| Similar limit | 2 | 2 | 2 |
| Storage key | `failspan-v1` | `bridgeworks-campus-v1` | `ecos-neet-v1:<profile id>` (planned; the game's own keys are `ecos-profiles-v2`, `ecos-progress-v2:<id>`, `ecos-synthetica-v1[:<id>]`) |
| Data format | row-based `data/q/<l>.json` `{s,q:[row\|null]}`, 5-field rows | row-based, 7-field rows | id-based records `{id,topic,chip,tier,source,licence,…}` from the hub |
| Data path | `data/q/`, `data/levels.json` | `docs/data/q/`, mirrored in `web/data/q/` | hub `batches/{activeQuarter}/neet-*.json` (now `q1`), chips from `mappings/neet-topic-chip.json` |
| Question order | row order | row order | **ascending id, as `games/ecossynthetica.json` states; Full NEET is the 6 files in id order [D6]** |
| Live questions | 1,080 to 4,140 per class, bank check PASS | 334 to 3,595 per class, **rule 7 FAILS (6 problems); cleaned in its own release first [D3]** | 4,275 total, sizes PASS, **similar PASS since release 3b (01-Dec-2026): 5 real repeats archived additively, 21 reviewed-distinct groups (64 questions) on the allow-list [D4]** |
| Bengali | interface only; 0% of questions | interface **required for all new texts [D7]**; 0% of questions | 0% (flag only, not required) |
| Published | `main` at `/` (Pages) | **`master` at `/docs`** (Pages); `web/` is a mirror | `main` at `/` (Pages) |
| Service worker cache | `setu-shilpa-v11` (**v12 when it gets the 503 and Retry [D2]**) | `bridgeworks-campus-v16` | `ecos-v6` |
| Chips | none | none | Physics, Chemistry, Organic Chemistry, Botany, Zoology (Biology removed) |

## 3. Files

**A. Copy unchanged:**
- `js/unlock.js` (FAILSPAN `46c8a77`, sha256 `377ce4ae…`)
- `tools/similar.py`
- `tools/check_bank.py` plus `tests/similar.test.py` and `tests/bank.test.py`. For NEET, use the hub's extended copy (`NCERT_QA_Hub/tools/check_bank.py`, which keeps the row checker under `--rows`).
- The `sw.js` pattern:
  - core files must all succeed; every level and the handbook are cached in the background, best effort;
  - every request uses `cache: "reload"`; `data/archive/` is never cached;
  - an uncached file offline gets a real 503;
  - the page shows an offline message with Retry.

  **Source: BridgeWorks `sw.js` (`56e9f7a`) and its Retry message in `js/game.js`.** FAILSPAN gets the same 503 and Retry in its own small release after BridgeWorks is live, so all three games end up on one pattern **[D2]**.

**B. Small adapter per game:**
- the level list, and its `n` (live count) per level;
- the `pool()` input: row index `q.i` for BridgeWorks, id-order position for NEET **[D6]**;
- `CORE_ASSETS`, the cache name, and `EXTRA_ASSETS`;
- `check_bank.py` settings (`--root`, `--data`);
- the start-class warning text and the locked-class modal text in i18n. **English and Bengali are both required before publishing [D7].**

**C. Write fresh for each game:**
1. **Migration** from that game's own old save. It must give the same open classes as the old rule on the commit before the change.
   - For BridgeWorks it also covers saves with `start = -1`. It runs in BridgeWorks' own wrapper, and `js/unlock.js` stays unchanged (§5A) **[D5]**.
2. **Class-name formatter** (`lname`, `bankName`).
3. **Old-save fixture**, made by running that game's **current live** code (like FAILSPAN's `tests/old-save-class12.json`). Never write it by hand.
   - For BridgeWorks, make two fixtures: one with a picked class, one with `start = -1` and progress **[D5]**.
4. **"Never lower" merge groups** for that game's save fields:
   - BridgeWorks has the same fields as FAILSPAN, and **no merge code today**. `preview` is no longer used but stays in the save, untouched and not merged **[D1]**.
   - NEET has `done` (id bitmap, bitwise OR), `doneN` (the higher), `unlock` (union and the higher count), `start` (first pick wins).

## 4. Porting checklist, one game at a time (BridgeWorks first, then EcosSynthetica, then the FAILSPAN `sw.js` release [D2])

**Release order [D2] [D3]:**

| Release | Contents |
|---|---|
| 1 | BridgeWorks bank cleanup (steps 1 to 3, publish, live check) |
| 2 | BridgeWorks unlock change (steps 1 and 4 to 10) |
| 3 | EcosSynthetica: the hub NEET archive first (step 3), then NEET practice (steps 1 and 4 to 10) |
| 4 | FAILSPAN `sw.js` 503 and Retry (steps 1, 6 to 10) |

Each release has its own undo command.

1. **Freeze the baseline.** Record the live commit, `git rev-parse origin/<published branch>` and local HEAD, and write the undo command now:
   `git push --force-with-lease=<branch>:<current-live-sha> origin <previous-sha>:<branch>`
   Check that origin and local point to the same commit.
2. **Generate the old-save fixture(s)** by running the game's current live code in a headless browser: play to a mid state, then copy the localStorage value. BridgeWorks needs two fixtures (§3C) **[D5]**.
3. **Clean the bank** with `check_bank.py` and test until it gives ALL PASS.
   - **BridgeWorks:** archive 7 questions into a new `docs/data/archive/` (mirrored in `web/`). This is **its own release, before the unlock change [D3]**.
   - **NEET (done in release 3b, 01-Dec-2026):** the owner reviewed the 23 flagged groups. 5 real repeats were archived additively, like Phase 1b (`archive/neet/removed-2026-12-01.json`, ids appended to `mappings/neet-excluded-q1.json`). The other 21 groups (64 questions) are distinct questions and are listed in `review/neet-reviewed-distinct-q1.json`, which `check_bank.py` respects (see §5B). Batch files and `manifest.json` stay byte-identical, which `tests/fetched_files.test.py` checks **[D4]**.
4. **Copy the files in 3A and add the adapters in 3B.** Test: `unlock.test.js` with the game's own `levels.json`, `similar.test.py`, `bank.test.py`. Also check that every new interface text has a Bengali line **[D7]**.
5. **Write the migration and the merge (3C).** Test separately:
   - an **existing player** from the fixture keeps every class and question that was open, compared against the **commit before the change**;
   - a `start = -1` player keeps Class 8 full **[D5]**;
   - a **brand-new player** who picks a high class has the lower classes locked. That is correct and not a regression.
   - two tabs never lower saved progress;
   - `?unlock` writes nothing to localStorage.
6. **Change the service worker** (new cache name, the 503, Retry). Test: offline reload, an uncached class gives the offline message, and Retry works once back online.
7. **Browser tests on Windows.** Use **short profile folder names** (for example `C:\t\p1`), because Chrome's cache fails past 260 characters. Test at phone width too (`tests/phone.html`).
8. **Publish the exact commit that was tested.** Push it, confirm that `origin/<branch>` equals the tested SHA, and for BridgeWorks confirm that `docs/` and `web/` are byte-identical.
9. **Live checks** on the Pages URL, both laptop and phone: a new visitor, and a returning visitor. A returning visitor can need **about 10 minutes plus one more visit** to get the new version; check the cache name in DevTools.
10. **Keep the undo command** from step 1 next to the release note until the live checks pass.
    - **After BridgeWorks release 2 passes, update the hub's `games/bridgeworks.json`** (commit checked, no HUD bar, new unlock rule). This is a separate additive hub commit; fetched files are untouched **[D8]**.

## 5. Game-specific notes

**A. BridgeWorks, which runs an older rule today** (`docs/js/game.js`, identical to `web/`):

What the code does now:
- classes up to the starting class are **fully open**, so **lower classes are open, not locked**;
- a higher class is half open (every second question) when the previous class is 50% covered, and fully open at 100%;
- a locked class gives a timed preview of 5 questions every 5 hours (`S.preview`);
- the starting-class picker shows no warning;
- there is no two-tab merge.

What must change:
- add R1 to R8 and R12 by loading `js/unlock.js`;
- replace `openShare` and `HALF_AT`;
- **remove the timed preview** (`PREVIEW_QS`, `PREVIEW_HOURS`, `previewState`, `usePreview`, the "come back in …" modal). The 10-question demo replaces it, and `S.preview` stays in the save, unused **[D1]**;
- add the start warning and the locked-for-good modal, in English and Bengali **[D7]**;
- add `mergeSave`.

What the migration must keep:
- every class at or below the old start stays **full**;
- 100% covered gives full, and 50% gives `half` (every second question);
- **an existing save with `start = -1`:** Class 8 stays full, as the old code treated it as start 0, and the old 50%/100% rule is applied to the classes above. BridgeWorks' wrapper writes this into `unlock.full` and `unlock.half`, because `js/unlock.js`'s `migrate()` skips `start < 0`. The start picker is still shown, and whatever start is picked later, Class 8 stays full (R6, R11) **[D5]**;
- `done`, `doneN`, builds, stars, badges, treasury and weekly stay untouched;
- the `v8` migration still runs first.

Risks to existing players:
- **(a)** a migration bug would take away classes they had open; protect against this with both fixtures and the compare against the previous commit;
- **(b)** a `start = -1` player keeps Class 8 and the old half/full classes; any other class shows a 10-question demo **[D5]**;
- **(c)** the coverage percentage changes to a "right out of 100" count, and the help texts need rewording in English and Bengali **[D7]**;
- **(d)** players who were waiting on the 5-hour preview now see a 10-question demo instead. That is more questions, never fewer **[D1]**.

**B. EcosSynthetica, where NEET practice is a new feature:**
- Today NEET appears only on `qa-bank.html` (the "Eco Professional · NEET & MBBS" and "Extra-Edge" tabs). The game itself has no NEET mode.
- Tiers: NEET 11, NEET 12 and Full NEET (the 6 files of 11 and 12 together), plus MBBS, which stays hidden and empty in the hub (private repo).
- Chips: Physics, Chemistry, Organic Chemistry, Botany, Zoology.
- Progress is an **id bitmap** per tier and profile. Question order is ascending id as the hub config states, and new ids are only ever appended **[D6]**.
- **Existing profiles get every NEET tier fully open.** New profiles: demo 10 / step 10 / full at min(100, …), with no permanent lock.
- **The NEET similar check passes before the game ships [D4].** The "38 to archive" was the rule's mechanical count, not 38 checked repeats. After the owner's review (01-Dec-2026), 5 real repeats are archived additively (28645, 7886, 13696, 13724, 13708; kept twins 13746, 7850, 13686, 13660, 13656), and 21 groups (64 questions) stay live as distinct questions on the allow-list `review/neet-reviewed-distinct-q1.json` (group, exact ids, class, reason, reviewer, review_date).
- **How the allow-list is enforced.** `tools/check_bank.py` exempts a group only while its live ids are exactly the listed set: a new, held or incoming question in the same shape ends the exemption. Every run prints `EXEMPT N questions in G groups`. The checker fails if a listed id is not live, an id is in two groups, a group spans more than one similar shape, or a reason, reviewer or date is missing. The archive-repeat check is never exempted. The loader needs no change, because it does not apply the similar rule and only skips excluded ids.
- **Files the games fetch from the hub must stay byte-identical** (`manifest.json`, `batches/*`). The hub's `tests/fetched_files.test.py` checks this against `c377692`.

## 6. Known limits

1. **Progress is per device.** Clearing browser data resets the starting class, and with it the lock.
2. **A pool of 10 or fewer cannot avoid repeats.** The no-repeat window falls back to 1.
3. **`similar_key()` cannot tell squares from cubes.** Because numbers are replaced, a sum of squares and a sum of cubes count as similar (this is how NIT row 3844 was archived).
4. **Two quirks of `similar_key()` are frozen on purpose:**
   - a superscript digit joins the number before it (`10⁻⁵` becomes one token);
   - capital letters are ignored.
5. **Generated questions can have wording slips.** The NEET checker flags 1,270 wording pairs and 13 "figure/diagram" questions for review.
6. **Bengali is 0% for NEET** (4,280 of 4,280 questions missing). For BridgeWorks, Bengali covers the interface texts only, not the questions **[D7]**.
7. **MBBS needs a named, medically qualified reviewer**, with `reviewer` and `review_date` on every question.
8. **The "no repeat in 10" list (`RECENT`) is per tab and is not saved.** It survives leaving and re-entering a class, but not a page reload.
9. **Licence.** Anything added to the public hub must be original or openly licensed, with source and licence on each question.

## 7. Where the current state contradicts the brief

1. **The 503 and the offline message with Retry are not in FAILSPAN.** FAILSPAN `sw.js` returns nothing for an uncached file offline, and it has no Retry. Both exist only in BridgeWorks `sw.js` (`56e9f7a`). → **Resolved: BridgeWorks is the source; FAILSPAN gets them in release 4 [D2].**
2. **BridgeWorks has a timed preview** (5 questions every 5 hours) that overlaps with the 10-question demo. → **Resolved: removed; the demo replaces it [D1].**
3. **BridgeWorks lower classes are open today.** Adding the permanent lock does not take away a class any current player has open, but it is a new restriction for new players.
4. **The BridgeWorks bank fails rule 7 today:** 5 groups over the limit, 1 group with identical numbers, 7 questions to archive. It has no `data/archive/` folder. → **Resolved: cleaned in release 1, before the unlock change [D3].**
   - These figures (5 groups over the limit plus 1 group with identical numbers, 6 problems in all, 7 questions to archive) are the same finding counted two ways, not two separate findings.
5. **The NEET bank failed the similar rule:** 13 groups over the limit and 13 groups with identical numbers (23 groups, 72 questions, 29 problems). The 38 the rule would remove were a mechanical count. Most of these flags are false alarms: `similar_key()` ignores capitals (II × ii looks the same as Ii × Ii), and it does not read options, which is where the "which statement is correct" questions keep their statements. → **Resolved in release 3b (01-Dec-2026): 5 real repeats archived additively, 21 reviewed-distinct groups (64 questions) on the allow-list; 4,275 live, all bank rules pass [D4].**
6. **BridgeWorks branches:** local `main` and `origin/main` and `origin/master` are all at `379d9d3`. Pages serves `master /docs`, and the remote default `HEAD` points to `master`. Pushes have to go to `master`.
7. **The hub's `games/bridgeworks.json` is out of date.** It says "checked at `106d96f`" and that BridgeWorks loads the HUD bar. Since `41f7b03` the HUD bar is removed from `docs/index.html`, and BridgeWorks is now at `379d9d3`. → **Resolved: updated after BridgeWorks release 2 [D8].**
8. **EcosSynthetica's `sw.js` (`ecos-v6`) is the weakest of the three:** it has no `cache: "reload"`, ignores core-file failures, and does no background caching. Its commit message says "offline sw.js v2", which does not match the cache name. Separately, `qa-bank.html` and `www/qa-bank.html` differ.

## 8. Decisions (all applied as suggested, 29-Nov-2026)

| # | Decision | Applied in |
|---|---|---|
| D1 | Remove the BridgeWorks timed preview; the 10-question demo replaces it, and `S.preview` stays in the save, unused. | §3C, §5A, §7.2 |
| D2 | FAILSPAN `sw.js` gets the 503 and Retry in its own release after BridgeWorks. | §2, §3A, §4, §7.1 |
| D3 | The BridgeWorks bank cleanup (7 questions) is a separate release before the unlock change. | §2, §4, §7.4 |
| D4 | NEET similars are cleaned additively in the hub: the 5 owner-confirmed real repeats are archived, and the 21 reviewed-distinct groups (64 questions) are on the allow-list `review/neet-reviewed-distinct-q1.json` (release 3b, 01-Dec-2026); batch files stay byte-identical. | §2, §4, §5B, §7.5 |
| D5 | BridgeWorks saves with `start = -1` keep Class 8 full plus the old half/full classes; done in BridgeWorks' own wrapper, with `js/unlock.js` unchanged. | §3C, §4, §5A |
| D6 | NEET order is id order as the hub config states (Full NEET = the 6 files in id order). | §2, §3B, §5B |
| D7 | Bengali is required for the new BridgeWorks interface texts; question text stays English. | §2, §3B, §4, §5A, §6 |
| D8 | Update the hub's `games/bridgeworks.json` after BridgeWorks release 2. | §4 step 10, §7.7 |

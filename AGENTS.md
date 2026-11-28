# Mugen Char Linter — Agent guide

Stdlib-only tool that lints MUGEN character **text** files (`.cns` / `.cmd` / `.air`), never media. Not an Ikemen linter (that is later).

- `mugen_char_linter.py` — all logic + CLI
- `mugen_char_linter_gui.py` — Tkinter GUI, imports the core. No `tkinterdnd2`, no pip deps in the shipped app. PyInstaller is a local build-time exception only.

Read the `.py` files. This doc is invariants and landmines, not a changelog. After any change to behavior, update **this file** — keep it short.

## Rules

1. **Don't guess the engine.** Confirm sctrl params from https://github.com/potsmugen/ikemen-merged-docs/blob/main/static/sctrl_mugen11.md. Maintainer-provided before/after examples, and real MUGEN files (character comments, KFM, etc.) also count. Runtime facts already in this guide stay. If a new question isn't covered by those, ask the maintainer. **Never consult Ikemen documentation/wiki as a source for MUGEN facts** - Ikemen is a different, diverging, still-changing engine (see Parked); anything sourced from its docs, even to cross-reference or corroborate, is guessing the wrong engine. That includes ikemen-engine/Ikemen-GO's own wiki pages (Character features, State controllers (new), etc.) - separate from the sctrl_mugen11.md doc above, which is MUGEN 1.1-only despite living in a repo with "ikemen" in the name.
   MUGEN source (third party): https://github.com/zxmarcos/mugen-unleashed, a recompilation of MUGEN 1.1 Beta 1 P1 rebuilt from the original binary, not Elecbyte's own code. Parsing is in `src/sctrl.c` and `src/cnsparse.c`. It counts as MUGEN evidence for Rule 1; if it conflicts with the docs, tell the maintainer instead of silently changing the tables.
2. **Real files beat synthetics.** Prefer KFM / real characters the maintainer actually tests with.
3. **Non-destructive default:** comment-out, not delete. In-place changing runs back up: `.bak` is the original (never overwritten); later changing runs write `.bak2`, `.bak3`, …. No backup and no rewrite when the file is already clean. Analyze / `--dry-run` writes nothing except an optional `.diff`.
4. **Ask the maintainer before building** when scope is ambiguous.
5. **MUGEN parameters only.** If Elecbyte MUGEN ever accepted a name (including deprecated dual names), allow it. If it is not a MUGEN parameter, prune it (when the controller type is known). Do not maintain a denylist of foreign keys.

## Architecture

**Params.** `SCTRL_PARAMS` is own keys only, then flattened at import by `_resolve_sctrl_params()` from:

- `SCTRL_INHERITS`: projectile←hitdef, reversaldef←hitdef, modifyexplod←explod, allpalfx/bgpalfx←palfx, appendtoclipboard←displaytoclipboard, changeanim2←changeanim, selfstate←changestate, superpause←pause
- `SCTRL_PREFIX_INHERITS`: projectile also gets AfterImage keys as dotted `afterimage.*` (never underscores)

Edit the own sets + inherit tables, not the resolved copies. `'statedef'` is Statedef-block keys, not a controller type.

`var()`/`fvar()`/`sysvar()`/`sysfvar()` shorthand is only valid on VarSet/VarAdd/ParentVarSet/ParentVarAdd, checked per-controller via `is_var_shorthand_allowed()` - not `ALWAYS_ALLOWED`, which is only for keys valid on every controller. Doc says sysvar/sysfvar actually crash the Parent* versions; deliberately not pruning that separately - too niche to maintain, and the engine punishes it directly.

`SKIP_PRUNE_TYPES` = `{null}`. `null` is disable-in-place (keep every key). `zoom` is 1.1 beta; its keys (`pos`/`scale`/`lag`) come from the MUGEN source. Empty own-sets are `set()`, not `{}`. Those empty sets are not used for validation.

**Value validation (CNS).** `ENUM_VALUES_BY_TYPE[ctrl_type][key]` — domains are per controller type, not global per key name. Currently: Trans/Explod/ModifyExplod `trans` = `{default,none,add,add1,addalpha,sub}`; AfterImage `trans` and Projectile `afterimage.trans` = same full set as Trans (same parser in the MUGEN source); Explod/ModifyExplod/Helper/Projectile `postype` = `{p1,p2,front,back,left,right,none}` (doc omits `none` on Helper/Projectile; confirmed it works); Explod/ModifyExplod `space` = `{stage,screen,auto}` (`auto` confirmed in the MUGEN source). What a bad value does varies (MUGEN 1.1b1 source): Explod/AfterImage `trans` (an invalid one also skips that line's `alpha`) and Explod `space` are silently ignored, same dead-line outcome as an unknown key. A bad `postype` (Explod/ModifyExplod/Helper/Projectile) and a bad `trans` on the Trans controller are parse errors that stop the character from loading. Deliberately narrow: only literal closed-enum keys, never numeric/expression-valued params. Case-insensitive, exact spelling only. Known edge case, left as-is: a non-UTF-8 byte after the value (e.g. cp1252 NBSP `0xA0` → `\udca0` via `surrogateescape`) isn't stripped, so `none<0xA0>` flags as invalid. Unconfirmed whether the engine accepts it; don't fix unless a real file hits it. Only checked on a key that already survived pruning. Toggle `do_check_values`, tag `[CNS Invalid Value]`, stat `invalid_values_removed`. Expanding requires Rule 1 sourcing — don't guess a key's enum domain, don't assume it's identical across types.

**Invalid-flags cleanup (CNS, on by default):** text the engine silently drops inside a value. Not a dead line (a `hitflag` line replaces the default `MAF` even if all its letters are junk; a truncated `attr` still sets the rest), so the fix keeps behavior: the original is handled per `removal_mode` (comment/tag/delete) and a cleaned copy is written right after it. Own toggle `do_clean_invalid_flags` (CLI `--clean-invalid-flags`), tag `[CNS Invalid Flag]` (in `LINTER_TAG_NAMES`), stat `invalid_flags_cleaned`; GUI "Invalid flags", third in the CNS group (after Invalid values, before Duplicate parameters). Deliberately not part of the invalid-values check, which only removes lines. Skips lines already removed as unknown/duplicate.
- `hitflag`/`guardflag` (HitDef/ReversalDef/Projectile): characters outside `+ - A D F H L M P` (`HitFlags_Parse`; spaces and commas are skipped too but harmless, not reported). A value with no valid letter left is left alone (engine reading of that unconfirmed).
- `attr` (`clean_attr_value`, a port of `HitDefAttr_Parse` in `src/cnsparse.c`; same parser everywhere in `src/sctrl.c`): HitDef/Projectile/ReversalDef `attr`, ReversalDef `reversal.attr`, HitBy/NotHitBy `value`/`value2`, HitOverride `attr`. State letters (only A C S), then comma-separated classes (NA, ST, HP...). The engine counts items up to the first bad or malformed item (class followed by a letter/digit/`_`, or no comma between items); that item and everything after it are dropped (`S, NA, XX, SA` acts as `S, NA`; `NAx` and `NA SA` likewise). The cleaned value is the prefix the engine uses. A bad state letter is an engine load error: left alone (lint only). Trailing commas/whitespace are harmless, not reported. An empty cleaned value is left alone. The `HitDefAttr` trigger is an expression, not touched. The port was fuzzed against the real C function (cleaned and original parse to the same result).

**First-letter normalize (CNS, opt-in):** rewrites loose values to a canonical form, same engine behavior (MUGEN 1.1b1 reads only the first letter; maps in `FIRST_LETTER_BY_TYPE`, from `src/statedef.c`/`sctrl.c`). Same pattern as the hitflag cleanup: the original line is handled per `removal_mode` (comment/tag/delete, also in the `.bak`) and the rewritten line is written right after it. Statedef `type`/`movetype`/`physics` and StateTypeSet `statetype`/`movetype`/`physics` -> single uppercase letter (`stnd` -> `S`, `unch` -> `U`); HitDef/ReversalDef/Projectile `animtype`/`air.animtype`/`fall.animtype`/`ground.type`/`air.type` and Explod/ModifyExplod/Helper/Projectile `postype` -> lowercase word (`frnt` -> `front`; `p` + `2` -> `p2`, other `p` -> `p1`). Values already equal to the letter or the full word in any case (`s`, `stand`, `Front`) are left alone; so are non-single-word values, unknown first letters (engine load error, deliberately not flagged: lint only) and Statedefs with number < 0. Never rewrites a line that is being removed as unknown/invalid/duplicate. `space`, `trans`, `helpertype`, `hitflag`/`guardflag`, `attr` are out of scope. StateTypeSet `value` is not covered (never requested). Toggle `do_normalize_values` (CLI `--normalize-values`, default off even with `-y`), tag `[CNS Normalized Value]` (in `LINTER_TAG_NAMES`), stat `values_normalized`. GUI checkbox is second to last in the CNS group (above Normalize state headers), default off.

**CNS** (`process_file`): prune unknown keys, dedupe within a block (keep **first** — engine skips later dups), normalize `[State]` headers to the enclosing `[Statedef N]`. Any bracket header ends a state block (a `[Command]` after `[State -1]` is not part of it). Header rewrite must preserve original comment whitespace. Header normalize is **counted only, never logged per line**.

On VarSet/VarAdd/ParentVarSet/ParentVarAdd, `v`/`fv`/`var()`/`fvar()`/`sysvar()`/`sysfvar()` are one shared "target" slot, not independent keys. Which line is used comes from `parse_var_value` / `parse_var_line` in `src/sctrl.c`, not from plain file order: with a `value` line it's `v`, else `fv` (`var(...)` lines are ignored); without `value` it's the first `var(...)` line (`v`/`fv` are ignored; the Parent* versions also skip `sysvar`/`sysfvar`). `used_var_target()` picks that line and the rest are removed as dups, same `[CNS Duplicate Parameter]` tag, no separate tag. If the engine uses none of them, all are left alone. `value` is the payload on these four, not a target: still plain per-key dedupe. Goes through the existing `do_dedupe` + removal_mode toggle, no separate flag.

**Negative-state `persistent` (CNS):** confirmed no-op in states -1/-2/-3, flagged on any state controller there (value irrelevant). State number = enclosing `[Statedef N]`, tracked independently of `do_headers`; falls back to the `[State N]` number only for Statedef-less (WinMUGEN) files. Toggle `do_negative_persistent`, tag `[CNS Negative-State Persistent]`, stat `negative_persistent_removed`. Excluded from dedupe (it's already gone).

**Keys:** MUGEN reads a key up to the first blank or `=` (`Ini_LineHasKey` in `src/ini.c`), so `trigger1 time = 0` acts as `trigger1 = 0`. `engine_key()` applies this to CNS and CMD block lines; judge and dedupe by that key, never by the full text before `=`. The `var(...)` family keeps its full text.

**Malformed headers (CNS/CMD/AIR):** a line starting with `[` whose text (cut at the first `;`, even in quotes) doesn't end with `]` ends the current section but opens none (`Ini_Parse` / `Ini_GetValue` in `src/ini.c`); the lines under it are dead until the next real header. `is_malformed_header` ends the block the same way. The header is never commented out, or the dead lines would join the block above. Log only (`[CNS Malformed Header]` / `[AIR Malformed Header]`, with the garbage toggle), no stat, not in `LINTER_TAG_NAMES`.

**Garbage (CNS):** a line is garbage iff it has **no top-level `=`**. Any `[...]` header is structure (`is_any_header_shape`), never garbage, and so is a malformed one — do not whitelist section names. Do not reintroduce `is_plausible_key` / key-shape checks.

**CMD** (`process_cmd_file`): only `[Command]` / `[Remap]` / `[Defaults]`. Never dedupe `[Command]` blocks by `name` (alternate motions). Official keys only: Command `name`/`command`/`time`/`buffer.time`; Defaults `command.time`/`command.buffer.time` (fallback values for the matching per-Command keys); Remap `x,y,z,a,b,c,s`. Confirmed via a real character's `.cmd` header comments (Rule 2), not Ikemen docs (Rule 1) - a stock `.cmd` documents `buffer.time` directly.

**Routing:** `classify_file()` returns only `'cns'` or `'air'`. Every non-AIR file runs **both** CNS and CMD engines. `.def` discovery uses `st`/`st0`/…/`cmd` and `anim` — not `stcommon`, not `cns`. Role from `.def` beats file extension.

**AIR** (`process_air_file`): `[Begin Action N]` only. Duplicates keep first. Empty actions can bake the next-action fallthrough, then that baked body is garbage-scanned. Shape only — do not count commas or validate sprite/timing/clsn values. Recognized: blank, `;`, any line starting with a digit or `-` (frame or coords; field count is not a garbage test), `Loopstart`, `Interpolate offset/scale/angle/blend`, anything starting `clsn` (`Clsn2:` / `Clsn2Default:` / `Clsn2[0] = …`). Anything else is garbage. “Has content” = any non-comment line (cheap; a junk-only body still counts as non-empty).

**Logs:** spelled-out tags (`[CNS Unknown Parameter]`, …). Unknown-param lines include `(type=…)`. Summary verb is "removed". Align summary with `W = 35`, not hand-spaced. Dry-run wording is "no input files were modified" (a `.diff` may still be written). Every line under a heading is indented two spaces. No bullets. Dry-run only prints `(would overwrite/write to …)` when the file would actually change.

**File I/O:** `read_text_file` → `TextFile` (text with LF endings, BOM, newline). Decoded as UTF-8 with `surrogateescape`, so non-UTF-8 bytes (Shift-JIS/cp1252) round-trip exactly and are never whitespace — don't switch to Latin-1 (`strip()` would eat bytes 0x85/0xA0). Log text goes through `printable()`. `commit_output` writes back with the same encoding/BOM/newline and keeps a missing final newline missing. Split file text with `split_lines`, never `str.splitlines()`. Compare paths with `same_file`, never `==`. Folder mode maps outputs via `plan_output_paths` (clashing names go in a subfolder named after the source folder). `.def` files are read-only and may use the ANSI code page (`read_def_text`).

**Backups:** write only when content actually changed (`commit_output`). That includes Run and `--output-dir` copies — "No changes needed." means the file on disk is not touched. `.bak` is a byte-for-byte copy (`shutil.copy2`) of the original from the first changing run and is never overwritten. Later changing runs write `.bak2`, `.bak3`, … (`allocate_backup_path`). No rewrite, no backup, no `.diff` when unchanged.

**Removal modes:** `removal_mode` is `'delete' | 'comment' | 'tag'`, shared uniformly by every fixer (CNS/CMD prune+dedupe+invalid-value, both AIR removal paths, all garbage-line handling). `'tag'` is `'comment'` plus the exact bracketed tag from that line's log entry embedded right after the `;` — e.g. `; [CNS Garbage Line] blablabla` — via `comment_out(raw, tag)` / `maybe_comment_out(line, tag)`. Tag text must match the log line's bracket text verbatim (own literal per call site, not derived) - keep them in sync by hand if a tag string changes. `tag=None` (i.e. plain `'comment'` mode) preserves the old plain `"; " + text` output exactly.

**GUI:** one file list; garbage and tagged-line checkboxes live in the "Global checks" group; "Comment out" is the first radio. Checkboxes within a fixer group (Global/CNS/CMD/AIR) are ordered by importance, most important first — not alphabetically, not by implementation order. Log filter is display-only (`self._full_log` stays complete). A compile check is not a GUI test; if your environment can't open Tkinter windows, ask the maintainer to run it.

Engines are a no-op on content they don't own (empirically). Re-check that if parsers change.

## Landmines (do not reintroduce)

- Don't whitelist garbage headers by name — `[Data]`/`[Size]`/… live in the same file as states when `cns` and `st` point at one path.
- Don't treat `type=null` as "zero params." Skip prune. Triggers stay on every type (`ALWAYS_ALLOWED` / `triggerN`).
- Don't put `justify=` on `ttk.Checkbutton`.
- Reads: `utf-8-sig`. Writes: `utf-8` (no BOM). If the output has no final newline, add one; if it already ends with `\n`, leave it.
- Always reconstruct `[State]` headers (trailing commas, comment spacing).
- Duplicate AIR action: comment the **header** too, not just the body.
- Don't log every header normalize. Don't log "DIFFERENT VALUE" on dups. `get_value()` is gone.
- `removal_mode` has three values now, not two - any new call site doing `if removal_mode == 'comment':` silently drops `'tag'` handling. Check for `in ('comment', 'tag')` instead. Processing APIs validate the mode explicitly; do not replace that with `assert`.
- Windows "Open file location": call `explorer /select,"<path>"` as a raw command string, never a Popen list (list quoting breaks paths with spaces → Explorer opens Documents).

## MUGEN param policy

Sctrl source (canonical): https://www.elecbyte.com/mugendocs-11b1/sctrls.html  
Sctrl mirror used for cross-checking: https://github.com/potsmugen/ikemen-merged-docs/blob/main/static/sctrl_mugen11.md  
Trigger source (canonical): https://www.elecbyte.com/mugendocs-11b1/trigger.html  
Already-accepted dual names (2002 / confirmed) stay in the tables even if 1.1 dropped them. Don't strip those to "match 1.1 only."

Dual names in the tables: PlaySnd `volume`+`volumescale`; Explod/ModifyExplod `vel`+`velocity` (docs list `vel`; confirmed `velocity` works); Projectile `velocity` only (`vel` is not read by MUGEN); Explod `supermove`+`supermovetime`; AfterImageTime / ExplodBindTime `time`+`value`; HitDef `attack.width` (2002, unused); Explod `alpha` (2002, `trans=addalpha`).

Also official-era: TagIn (`stateno`/`partnerstateno`/`ctrl`), RemapPal, VictoryQuote.

**HitBy / NotHitBy have no `attr` key.** Docs: `value` or `value2` (attr *string*), plus `time`. Examples are `value = S, NA`. `attr` is HitDef-only. Confirmed: `attr` on HitBy does nothing. Prune it.

A controller `type` not in `SCTRL_PARAMS` is unrecognized: skip prune (same as `SKIP_PRUNE_TYPES`). A known type only keeps keys in its resolved set (plus `ALWAYS_ALLOWED`).

## Regressions

- Projectile = HitDef ∪ own ∪ dotted `afterimage.*` (no `afterimage_time`)
- ReversalDef = HitDef ∪ `reversal.attr`. 1.1 text only names pausetime/sparkno/hitsound/p1stateno/p2stateno plus `reversal.attr`; the rest of HitDef is accepted anyway. How many of those extra keys actually work is unverified.
- ModifyExplod = Explod including `vel`/`velocity`; `postype` confirmed to work there
- PlaySnd keeps `volume` and `volumescale`
- `null`: no param prune. `zoom` prunes to `pos`/`scale`/`lag`
- TagIn keys above
- StateTypeSet keeps `value`: the engine uses it when `statetype` is missing (`src/sctrl.c`)
- CMD: only the official keys listed above; anything else on those sections prunes
- HitBy/NotHitBy: only `value`/`value2`/`time`
- Don't paste HitDef's list into Projectile again
- Empty sctrl own-sets are `set()`, not `{}` (a dict). `_resolve_sctrl_params` would survive either, but keep the type honest.
- HitDef `palfx.*` = full PalFX param set (`time`/`mul`/`add`/`sinadd`/`invertall`/`color`), not just time/mul/add — doc says "rest of the parameters are the same as PalFX". Kept as literal keys, not `SCTRL_PREFIX_INHERITS` (that mechanism assumes one resolve pass; Projectile/ReversalDef already consume HitDef's plain set in that same pass, so HitDef can't also be a prefix-inherit child without a second pass)
- Explod does NOT get `under` - confirmed it doesn't work; that key belongs to GameMakeAnim/EnvColor
- Confirmed against the MUGEN source: `z` on PosSet/PosAdd/VelSet/VelAdd/VelMul/TargetVelSet/TargetVelAdd (Offset has no `z`); `dir` on EnvShake and `envshake.dir`/`fall.envshake.dir` on HitDef (read, unused); `alpha` on AfterImage (`afterimage.alpha` on Projectile via prefix inherit)
- HitDef family also accepts `sprpriority` (engine fallback for `p1sprpriority`; no rename, the tool never rewrites keys)
- `postype` value check is first letter only (`p f b l r n`), per the MUGEN source — exact spellings like `front` are not required
- HitFallSet: the 1.1b1 source only reads `value` and `velocity = x, y`, and uses x for both fall velocities (the y value is ignored). `xvel`/`yvel` are what the 1.0 and 1.1 docs list, but the engine never reads them. Both stay accepted
- Tables stay MUGEN-only

## To verify (needs maintainer engine test)

- Normalize: canonical `U` for Statedef unchanged is the maintainer's choice, not checked against a real character.

- AfterImage `trans` / Projectile `afterimage.trans`: doc lists only `none,add,add1,sub`. Test `addalpha` and `default` (same doc-narrower-than-engine pattern as Helper/Projectile `postype = none`). AfterImage has no `alpha` key, so `addalpha` may parse but act as `add`.
- ReversalDef: which inherited HitDef keys beyond the 1.1-named ones actually work (see Regressions).

## Parked / don't do unless asked

- TODO: keys that are alternatives for the same setting, where the engine reads only one and the rest are dead. Consider treating the extra ones as duplicates (like the VarSet targets, `used_var_target()`) across all controllers. Known case: HitBy/NotHitBy `value` + `value2` (`src/sctrl.c` reads `value` first, `value2` only if `value` is missing). Needs a survey of `src/sctrl.c` for more cases (dual names such as `vel`/`velocity` are a candidate to check) and its own decision. For now `value2` is just cleaned by Invalid flags, which changes nothing in game.

- TODO: remove Statedef `type`/`movetype`/`physics` in negative states (ignored there). Needs its own sourcing and toggle; not part of the normalize fix.

- Ikemen linter — later or never. This tool is MUGEN (stable/dead). Ikemen is a live moving target.
- CMD motion-string parsing (`F,F`, `~`, `$`, `+`, …) — parameter names only, for now.
- CNS/CMD/AIR GUI tabs — keep one window.
- Shipped pip dependencies — stdlib only. PyInstaller is local/Git build for a double-click GUI.

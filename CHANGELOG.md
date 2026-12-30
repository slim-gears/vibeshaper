# Changelog

All notable changes to VibeShaper (called PromptCAD up to 0.2.0). The format follows [Keep a Changelog](https://keepachangelog.com/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Cheaper Inference and FreeAI presets for text prompts and design tools, with separate API keys in Settings.

## [0.13.0]

### Added
- **Multi-profile master sketches (`profiles` selector).** `extrude`, `revolve`, `sweep`, and `loft` now accept `"profiles"` (`"all"`, `"largest"`, `"smallest"`, entity ID or list, `{"within": ..., "exclude": ...}`, or `{"at": [x, y]}`) so multiple features on one plane can share a single master sketch instead of creating a new sketch for each feature. Added `BaseFeature.required_live_sketches()` and `BaseEntity.required_live_sketches()` so incremental delta rebuilds stay strictly Open/Closed.
- **Projected sketch geometry (`features/entities/project.py`).** Added an auto-discovered `"project"` sketch entity plugin supporting `faces`, `edges`, earlier `sketch` (with optional `entity`), `body`, and `cut_edges`, with optional `construction` and `linked` flags via Fusion's `project2` / `projectCutEdges`.
- **Helical & herringbone gears (`shapes/spur_gear.py`, `features/circular_pattern.py`).** Added `"helix_angle"` and `"herringbone": true` support to `spur_gear`, plus multi-feature `"features": [...]` support in `circular_pattern`.
- **Through-all, up-to-object, symmetric, and start-offset extents (`extrude`, `revolve`, `sketch`, `mirror`, `shell`).** Added `"to": "all"` (with `"direction"`), `"to"` planar face/plane selectors with `"to_offset"`, `"from"`/`"from_offset"`, and `"symmetric": true` on `extrude` and `revolve`; unified planar face selectors (including split coplanar faces) across `sketch`, `mirror`, and `shell`.
- **Aspect-aware viewport auto-fit and `focus` framing (`tools/view.py`).** `capture_viewport` now computes exact aspect-aware 3D bounding-box framing for `(width, height)` and supports optional `"focus"` targeting by component/body name or `[x, y, z]` mm center/radius/box.

### Fixed
- **Fusion 2 MiB single-attribute save corruption (`chat.py`, `VibeShaper.py`, `tools/design.py`, `palette/app.js`).** Compressed (`zlib` + base64) and chunked document attributes at `<= 256 KiB` per attribute (auto-healing oversized legacy attributes on open/reload), compacted large raw JSON user turn text into a concise summary pill, stripped stale `manifest` blobs from non-current versions, and pruned dead entity tokens in `tools/design.py` `Refs` during `get_overview` so large multi-version designs never cross Fusion's 2 MiB `Ns::SegmentSaver::save` ceiling.
- **Build AutoSave & re-entrant safety (`VibeShaper.py`).** Deferred Fusion's `automaticRecoveryBackupInterval` and `isAutomaticVersioningEnabled` in `try`/`finally` during `_BuildExecute`, added a `documentSaving` cancel guard mid-build, and isolated re-entrant MCP tool calls and `_SaveLater` writes during `adsk.doEvents()`.
- **Delta save stability (`dsl.py`, `VibeShaper.py`).** Pre-deleted parent `RigidGroup`/`AsBuiltJoint` items before deleting child or nested grandchild occurrences, rolled `timeline.markerPosition` past `tail_tokens` before deletion, added post-delta `ErrorFeatureHealthState` fallback detection, and cleaned both old and new group names on fallback.
- **Viewport camera mode & zoom restoration (`tools/view.py`).** Detected and preserved `"Perspective with Ortho Faces"` via Fusion's UI toolbar controls, applied a two-step camera update on `Perspective -> Orthographic` transitions so `setExtents()` is honored, and restored the untouched original camera in `finally:`.
- **Stale user parameter cleanup (`dsl.py`, `VibeShaper.py`).** Unified `dsl.delete_user_params()` to retry across parameter dependency chains when `deleteMe()` raises `RuntimeError` or `isDeletable` is `False`, and swept orphaned parameters from prior versions on replacement builds.
- **Consistent sketch & offset-plane hiding.** Unified `features/_helpers.hide()` across sketches, offset planes, extrude/revolve/sweep/loft, and circular patterns so helper geometry is never left visible.

### Changed
- **Coding agent guidelines (`AGENTS.md`).** Added Red → Green bug-reproduction-first rule and reinforced strict plugin boundaries and lean core on bug fixes as well as features.

## [0.12.2]

### Added
- **Permission-gated Autodesk Fusion add-in setup in `vibeshaper-dsl` skill.** When `vibeshaper-fusion360` MCP tools aren't connected, the skill now asks for explicit user permission before offering to download and extract the latest `VibeShaper-*.zip` release into Fusion's `AddIns` folder (Windows/macOS), or continues offline.

### Changed
- **Updated branding to "Autodesk Fusion"** across `plugin.json`, `.claude-plugin/plugin.json`, and `skills/vibeshaper-dsl/SKILL.md` (keeping both `autodesk-fusion` and `fusion360` search keywords).

## [0.12.1]

### Added
- **Recursive nested sub-assembly delta & in-place live joint updates (`dsl.py`, `joints/`).** `execute()` and `apply_delta()` now record recursive `sub_manifest` trees at every assembly depth, allowing `_delta_assembly()` to update individual nested leaf parts (preserving untouched sibling parts and parent `Joints`) and update `AsBuiltJoint` limits and motion values in-place via `BaseJoint.can_update_live()` / `apply_limits_and_motion()` with zero rebuilds.
- **Antigravity Marketplace plugin metadata polish.** Updated `plugin.json` with the official `$schema`, `license`, `keywords`, concise Marketplace description, and author attribution, plus Antigravity plugin install instructions in `README.md`.

### Fixed
- **Rotated sub-assembly repeated-child transform shift (`dsl.py`).** Deferred non-identity / multi-instance sub-assembly placement (`_place_component_start` / `_place_component_finish`) so nested children and `addExistingComponent` calls always build in an Identity parent frame (preventing Fusion 360's `(I - R_p) * p1` CopyPaste shift on `:2`/`:3` occurrences) and capture snapshots cleanly.
- **Shape step ID collisions across repeated `"include"` files (`dsl.py`).** `resolve_includes()` now prefixes shape step `"id"`s (and same-timeline references to them) via `_prefix_shape_ids()` so including the same file with shape macros multiple times never collides during `expand_shapes()`.
- **Frozen progress dialog on bulk parameter updates (`dsl.py`, `VibeShaper.py`).** Added live progress and cancellation checks inside `execute()`, `apply_delta()`, and `delete_version()` parameter loops, plus an automatic `DeltaFallback` when `> 40` parameters are both added and removed so bulk restructures delete the old timeline before creating parameters.

## [0.12.0]

### Added
- **4-tier Open/Closed incremental delta builder (`dsl.apply_delta`).** Updating an existing design now diffs against its recorded build manifest instead of replacing the entire model from scratch: Tier 1 updates parameters/finishes in-place with 0 geometry rebuilds; Tier 2 diffs assemblies per-component (leaving untouched components and joints intact); Tier 3 keeps unchanged timeline prefixes, applies in-place scalar edits via each feature plugin's `update_step()`, and uses timeline marker rollback to rebuild only modified suffixes in place while preserving timeline groups and restoring joint poses via `BaseJoint.apply_motion()`; Tier 4 falls back cleanly to a full rebuild on unsafe states (with `force_rebuild: true` available via MCP).
- **Modular multi-file `"include"` sub-components (`dsl.resolve_includes`, `dsl.load`).** Assemblies can now include external `.json` sub-component files recursively using paths relative to each JSON file's own location, with automatic `<id>_` parameter namespacing, parent parameter overrides, BOM traversal, MCP `path`/`base_dir` arguments on `validate_dsl`/`build_dsl`, and an **Open JSON file…** button in the chat panel.
- **Nested sub-assemblies, grounded instances, and pluggable motion joints (`joints/`).** Added recursive nested `components` sub-assemblies with slash-delimited instance paths (`"sub/child"`), `"grounded": true` on instances, and an auto-discovered `joints/` plugin registry supporting all 8 Fusion assembly joint types (`rigid`, `rigid_group`, `revolute`, `slider`, `cylindrical`, `pin_slot`, `planar`, `ball`) with limits, motion values, and full reverse sync/import.
- **Physical materials & visual color overrides (`materials.py`, `features/appearance.py`).** Added `"material"` and `"color"` support across top-level designs, components, instances, and standalone `appearance` timeline steps (hex, named colors with finish modifiers like `"matte black"` / `"anodized blue"`, RGB/RGBA arrays, and Fusion library names).
- **Non-equal chamfer distances (`features/chamfer.py`).** `chamfer` now supports two-distance (`distance2` / `flip`) and distance-and-angle (`angle`) chamfer modes in addition to equal-distance chamfers.
- **Viewport auto-fit, arbitrary angle rotations, and CT-like section views (`tools/view.py`).** `capture_viewport` now automatically zoom-fits every view, supports fixed-angle rotations (`rotate`), and supports multi-slice cutaway section views (`sections` with `axis`, `offset`, `offsets`, or `slices`).
- **MCP document/chat pinning & live progress dialog.** Added `list_documents` and `activate_document` MCP tools, `document_id` / `chat_id` targeting on write tools to prevent accidentally overwriting another open Fusion tab, and a native Fusion progress dialog during MCP builds and inspect operations.

### Changed
- **Strict Open/Closed plugin architecture for `sync.py` & `joints/`.** Moved per-feature reverse sync and import extraction onto `BaseFeature.sync_step` / `extract_step` across all `features/*.py` plugins and joint handling into `joints/*.py`, removing hardcoded feature/joint switches from `dsl.py` and `sync.py` and adding automated core-neutrality guard tests in `test_dsl.py`.

### Fixed
- **Hot-reload and thread/loft reliability.** Fixed plugin hot-reload to include `materials`, `features`, `joints`, `shapes`, and `dsl` on every build; hardened `thread` pitch/size matching and clearance offsets; fixed relative `"include"` resolution in **Insert → Insert VibeShaper Design…** and invalid spaces in disambiguated Fusion user parameter names; fixed nested leaf timeline scoping and symbolic joint limit preservation in `sync_dsl`.

## [0.11.0]

### Added
- **MCP Server service plugin & external agent plugin bundle (`services/mcp.py`).** Added an auto-discovered `services/` plugin architecture and a local Streamable HTTP MCP server (`http://127.0.0.1:18765/mcp`, plus a standalone `stdio` bridge) configurable under **Settings → Services → MCP Server**. External AI agents (Antigravity, Claude Code, Cursor) can inspect the open 3D design, capture viewport screenshots, validate/build parametric DSL designs, update parameters, read BOMs, and sync/import timelines. Includes bundled plugin manifests (`plugin.json`, `.claude-plugin/plugin.json`, `mcp_config.json`, `.mcp.json`, and `skills/vibeshaper-dsl/`).
- **Deterministic Sync from Fusion 360 (`sync.py`).** Added a **Sync** button on the active version card (and `sync_dsl` MCP tool) that inspects live Fusion 360 user parameters, sketch dimensions/curves, offset planes, feature dimensions, moved component instances, and newly added timeline features and syncs manual edits back into the current version's DSL in-place without calling an LLM or rebuilding geometry.
- **Import existing components/timelines & right-click context menu.** Right-clicking any component, occurrence, or body in Fusion 360 now offers **Import into VibeShaper** (or **Sync to VibeShaper** for VibeShaper-managed components), adopting existing Fusion timeline features and parameters into a chat as `v1` in-place. Also available via **Import from Fusion 360** in the chat panel and `import_dsl` in MCP.
- **Offset Face feature (`offset_face`) and thread clearance (`clearance` / `tolerance`).** Added the `offset_face` timeline operation (`features/offset_face.py`) with feature- and surface-based face selectors (`"flanks"`, `"non_planar"`, `"plane"`, `"cylinder"`, `"normal"`, `"at"`), plus a `"clearance"` parameter (with `"tolerance"` alias) on modeled `thread` features that automatically applies a negative Offset Face to loosen 3D-printed threads.
- **One-click Visual Review.** Added a **Review** button on the active version card (enabled for vision-capable models) that captures 4 viewport angles (iso, front, right, top) and asks the model to inspect and fix disconnected bodies, missing cuts, or alignment issues.
- **Insert & Save VibeShaper designs + Fusion toolbar icons.** Added **Insert → Insert VibeShaper Design…** (`.vshaper`, `.json`) in Fusion's toolbar, a **Save…** button in the JSON editor sheet, and light/dark toolbar/menu icons (`resources/`, `AddInIcon.svg`).

### Fixed
- **Anthropic Claude & Ollama model compatibility.** Removed deprecated `temperature` on newer Anthropic models, fixed extended thinking + `max_tokens` (`32000`) and `redacted_thinking` handling in `providers/anthropic.py`, forwarded tool-call images in a user turn for Ollama vision templates, switched Ollama structured output to `'json'` to avoid sequential-key grammar blocks, and added a duplicate tool-call loop guard in `llm.py`.
- **Component bounding boxes in design inspection.** `list_components` and `get_component` now include world-space occurrence `bbox` dimensions.
- **Clean build error handling.** Suppressed Fusion's modal error popup during automatic self-healing retries and avoided duplicate assistant messages in the retry conversation.

## [0.10.0]

### Added
- **OpenAI and OpenAI-compatible provider (`providers/openai.py`).** Added built-in support for OpenAI and any OpenAI-compatible endpoint (OpenRouter, DeepSeek, Groq, LM Studio, vLLM, Ollama `/v1`), including streaming reasoning, tool calling, vision tool results, and optional custom `base_url` and `name`.
- **Multiple provider instances (`multiple = True`).** Providers that opt into `multiple = True` (such as OpenAI) now offer an **Add provider** button on their Settings page so multiple endpoints can be configured side-by-side with their own display name, base URL, and API key.
- **Anthropic Claude provider (`providers/anthropic.py`).** Added built-in support for Anthropic Claude (`/v1/messages`) with extended thinking (`thinking_delta` + `signature_delta` preservation across tool turns), tool calling, and multimodal tool results.
- **Collapsible provider groups in the model menu.** The model picker dropdown now groups models into collapsible provider sections with model count badges, keeping only the currently active provider expanded by default.

## [0.9.0]

### Added
- **Loft feature (`loft`) and 3D sketches (`"plane": "3d"`).** Added the `loft` timeline operation (blending 2+ cross-section sketches with optional guide `"rails"`, `"centerline"`, and `"closed"` loop support) and `"plane": "3d"` sketches for `line`, `polyline`, `spline`, and `profile` curves using 3D world coordinates `[x, y, z]`.
- **Zero-config web search & page reading (`tools/web.py`).** Added `web_search` (DuckDuckGo Lite + Wikipedia fallback) and `fetch_web_page` so models can look up real-world object dimensions, datasheets, and mounting hole spacings, running off the main thread so network I/O never blocks Fusion's UI.
- **Viewport screenshot capture (`tools/view.py`).** Added `capture_viewport` (`needs = ('images',)`), allowing vision-capable models to render and inspect 1–4 camera views (`"iso"`, `"front"`, `"back"`, `"top"`, `"bottom"`, `"left"`, `"right"`, `"current"`) with multimodal tool results in both Ollama and Gemini.
- **Real-time tool call logging.** Tool calls and results are now logged immediately to `vibeshaper.log` as they execute, and summarized under `--- TOOLS ---` in the transcript.

### Fixed
- **Tools offered before opening the model menu.** Starting a turn before opening the model dropdown now defaults to offering tool-calling toolkits (with automatic retry without tools if an older Ollama model rejects them).
- **Tool summary label in the chat panel.** The collapsed tool pill in `palette/app.js` now displays the actual tool labels (`Searched the web for “…”`, `Captured viewport (…)`, etc.) instead of always saying `"Looked at your design"`.
- **Parameter expressions validated before building.** `dsl.validate()` now evaluates parameter expressions with `bom.Evaluator` so non-numeric strings or undefined parameter references are caught immediately in the LLM validation loop.
- **Removed mock backend from production palette code.** Extracted `MockBackend` and standalone mock fallbacks out of `palette/app.js` and `palette/bom.html`, and added a cross-platform Node.js test suite for `palette/app.js` in `test_dsl.py`.

## [0.8.0]

### Added
- **Fitted spline curves (`spline` and `profile` `"spline"` segments).** Added the `spline` sketch entity (open or closed periodic splines) and `"spline"` intermediate fit-point segments inside `profile`, dimensioned parametrically on every fit point and reported by `design.inspect_sketch`.
- **`"offset"` support on 3D `mirror`.** `mirror` steps now accept an optional `"offset"` distance on base planes (`"xy"`, `"xz"`, `"yz"`), and `tslot_profile` now extrudes one quadrant and completes the profile in 3D via native `mirror` features.
- **Auto-generated plugin reference in `DSL_SPEC.md`.** `dsl.sync_spec()` keeps Sections 4 and 5 of `DSL_SPEC.md` synchronized with live feature, sketch entity, and shape plugin `.prompt` specifications whenever `test_dsl.py` runs.

### Fixed
- **Stopping a build in progress.** Clicking **Stop** during geometry generation now immediately aborts remaining steps and rolls back the partial Fusion 360 transaction (including restoring any prior version replaced by a modification build).
- **Bill of Materials palette startup handshake.** Opening the Bill of Materials window for the first time in a session now waits for Fusion's asynchronous `window.adsk` bridge injection before sending `bom_ready`, instead of falling into standalone preview mode and staying on "Waiting for design…".

### Removed
- **2D sketch `mirror` entity.** Symmetric designs now model one half/quadrant and use native 3D `mirror` (`features/mirror.py`) instead of custom sketch solver mirroring.

## [0.7.0]

### Added
- **Floating Bill of Materials window.** Each built version card now has a `BOM` button that opens a wider floating palette (`palette/bom.html`) with `All` / `To Buy` / `To Make` filtering, search, live updates on parameter, build, chat, and theme changes, `Copy CSV`, and `Save CSV…`.

## [0.6.1]

### Fixed
- **Updating a design in an existing chat no longer crashes or stays stuck on "Building…".** Timeline group lookup now handles Fusion's `InternalValidationError` on `.index` for expanded or collapsed groups, and errors before a build starts cleanly end the active job.

## [0.6.0]

### Added
- **Per-component timeline groups.** Multi-component assemblies now group each part's occurrences and features into its own collapsed `<version> / <part>` timeline group instead of one monolithic group, while keeping version replace, undo detection, and suppression atomic.
- **Declarative JSON shape macros (`shapes/*.json`).** Any single-part design JSON can now serve as a parametric shape plugin in `shapes/` alongside Python `BaseShape` plugins, with auto-prefixed parameters and step IDs, optional `"inputs"`, `"presets"`, `"bom"`, and multi-pass nested shape expansion; `nema_motor`, `lead_screw`, `pillow_block`, and `spindle` now use `.json` macros.
- **Pluggable DSL features and sketch entities.** Timeline operations (`features/`) and sketch entities (`features/entities/`) are now auto-discovered plugins, each owning its schema, system-prompt syntax, validation, and Fusion build logic while keeping `dsl.py` plugin-neutral.
- **Bill of materials.** `python bom.py design.json bom.csv` lists everything to buy and make, with quantities: bought parts, screws, cut lengths, cables in metres, and the parts to print or machine. Counts follow instances and patterns. Designs, components and shapes can add items with `"bom"`; components can name their `"material"`.
- **Screws for bolt holes.** A `bolt_hole` with `"screw": {"length": ...}` adds its screws (rounded up to a stock length), nuts, T-nuts or heat-set inserts, and washers to the bill of materials.
- **Bought parts as shapes:** `nema_motor` (NEMA 14/17/23), `linear_rail` and `rail_carriage` (MGN7 to MGN15), `lead_screw` and `lead_nut` (T8), `pillow_block` (KP08), `shaft_coupler` and `spindle` (ER collet). Each has its mounting holes and the details that take up space (a motor's chamfered corners and cable connector, a carriage's end caps and grease nipple, a spindle's collet nut and power terminals), to design the parts around it, and lists itself in the bill of materials. `tslot_profile` lists its cut length too.

### Fixed
- **A cut in one part no longer cuts the parts placed against it.** Joins, cuts and intersects (extrude, revolve, sweep, coil) change only the bodies of their own component, so a carriage's channel no longer cuts into its rail.

## [0.5.0]

### Added
- **Assemblies.** A design can list several parts under `components`, each a Fusion component with its own timeline, sharing the design's parameters. `instances` place identical parts as copies of one component (turned and moved), so the parts list counts them and editing the component changes every copy. Changing a parameter that moves copies from VibeShaper's parameter list rebuilds the design so they move.
- **Build progress.** While Fusion builds a design, the panel shows a progress bar with the step being built.

### Fixed
- A length whose name contains "angle" (a rack angle's `angle_t`: "2 mm") is no longer created as an angle, which Fusion rejected.

## [0.4.0]

### Added
- **Pick edges by the step that made them.** Fillets and chamfers take `"edges": {"feature": "screw_cut", "exclude": "pocket_cut"}` to change only the edges a named step created.
- **Circular patterns around any point.** `circular_pattern` takes a `"center"`, so a part away from the origin (the second gear of a pair, say) is patterned around its own axis instead of the origin.
- **Spur gears in one step.** `{"op": "spur_gear", "module": ..., "teeth": ...}` builds an involute gear (one arc per tooth flank, within a few hundredths of a millimetre) that follows its parameters, including module and tooth count, when they change in Fusion.
- **Shape plugins** (`shapes/`): ready-made parts that expand into ordinary steps.
- **Bolt holes in one step.** `bolt_hole` cuts clearance holes for M2 to M12 bolts, with an optional counterbore, countersink or hex nut trap, sized from ISO tables plus a printing tolerance.
- **Vent grids.** `vent_grid` fills an area with round, hexagonal (honeycomb) or slot holes; the number of holes follows the area and hole size when they change.
- **T-slot profiles.** `tslot_profile` builds a 2020, 2040, 3030, 4040 (and similar) aluminum extrusion with its real section: corner blocks with lips, diagonal spars, a core with a bore, T-shaped slots and hollows between cells. Its sketch draws 1/8 of the section (1/4 for a 2040 or longer) and mirrors it. Every size can be overridden.
- **Grid patterns.** `linear_pattern` takes a second direction (`direction2`, `quantity2`, `distance2`).
- **Pick edges in a sketch's plane.** Edge selectors take `"on": sketch_id`, e.g. to chamfer only the rim of a hole at the face it was sketched on.
- **`profile` sketch entity**: a closed outline of lines and arcs (slots, rounded tabs).
- **`mirror` sketch entity**: copies earlier entities across a line, tied by symmetry constraints, like Fusion's sketch Mirror. Symmetric outlines are drawn once in part and mirrored.
- **`regular_polygon` sketch entity** (e.g. hex nut recesses), constrained like Fusion's polygon tool.

### Fixed
- Parameters such as `pitch_r * cos(20 deg)` are created as lengths, not angles.
- **Sketches follow parameter changes.** Sketch geometry is no longer fixed in place. Rectangles, lines and polygons get the constraints and dimensions you'd add by hand, so editing a parameter (a wall thickness, say) moves the geometry.

## [0.3.0]

### Changed
- **Renamed from PromptCAD to VibeShaper.** The add-in folder, its files, the settings folder (`%APPDATA%\VibeShaper`, `~/Library/Application Support/VibeShaper`) and the timeline group names all use the new name. To keep your settings, move them over from the old `PromptCAD` folder. Chats saved in designs by PromptCAD aren't shown.

## [0.2.0]

First public version.

### Added
- **Chat panel** docked in Fusion: describe a part, then refine it in follow-up messages. The model keeps the whole conversation.
- **Regenerate in place**: each chat owns one timeline group, and a new version replaces the previous one in a single undoable step. A failed rebuild leaves the previous version untouched.
- **Versions, JSON and parameters**: restore an earlier version, view or edit a version's JSON and build it, or change a parameter without asking the model.
- **Chats saved in the design**, so you can reopen a file later and keep refining. A chat can be deleted from the chat menu; the parts it built stay in the timeline.
- **Self-healing builds**: build errors go back to the model for a corrected design (up to 5 tries, configurable).
- **Build into a new component or a new body**, per chat.
- **Live streaming** of the model's reasoning, with Stop (Esc) at any time.
- **Pluggable providers**: Ollama (local) and Google Gemini, with model capabilities (images, thinking, tools) shown in the model menu and a per-model Think switch.
- **Design tools**: models that support tool calling can look at the open design (components, bodies, sketches, the timeline, parameters, the selection, distances) before building. Other models get a short text summary instead.
- **Pluggable tools**: toolkits are plugins in `tools/`, like providers.
- Settings and logs are kept in the user's own folder (`%APPDATA%\PromptCAD`, `~/Library/Application Support/PromptCAD`), outside the add-in.

[Unreleased]: https://github.com/slim-gears/vibeshaper/compare/v0.13.0...HEAD
[0.13.0]: https://github.com/slim-gears/vibeshaper/compare/v0.12.2...v0.13.0
[0.12.2]: https://github.com/slim-gears/vibeshaper/compare/v0.12.1...v0.12.2
[0.12.1]: https://github.com/slim-gears/vibeshaper/compare/v0.12.0...v0.12.1
[0.12.0]: https://github.com/slim-gears/vibeshaper/compare/v0.11.0...v0.12.0
[0.11.0]: https://github.com/slim-gears/vibeshaper/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/slim-gears/vibeshaper/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/slim-gears/vibeshaper/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/slim-gears/vibeshaper/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/slim-gears/vibeshaper/compare/v0.6.1...v0.7.0
[0.6.1]: https://github.com/slim-gears/vibeshaper/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/slim-gears/vibeshaper/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/slim-gears/vibeshaper/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/slim-gears/vibeshaper/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/slim-gears/vibeshaper/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/slim-gears/vibeshaper/releases/tag/v0.2.0

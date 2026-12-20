---
name: vibeshaper-dsl
description: >-
  Design, inspect, validate, and build parametric 3D CAD parts, assemblies, and BOMs in Autodesk
  Fusion using the VibeShaper JSON DSL and the vibeshaper-fusion360 MCP server. Use when the
  user asks to create, modify, inspect, or review a 3D CAD design or VibeShaper JSON file.
---

# VibeShaper Autodesk Fusion CAD & DSL Skill

Design, validate, build, and visually verify parametric 3D CAD models in Autodesk Fusion using the VibeShaper JSON DSL and the `vibeshaper-fusion360` MCP tools.

## Authoritative Specification (Self-Contained)

- **Via MCP tool (when `vibeshaper-fusion360` MCP is active):** Call `get_dsl_spec` (or read resource `vibeshaper://spec/dsl`).
- **Local checkout (when inside the repo):** `VibeShaper/DSL_SPEC.md`
- **Live DSL Spec (GitHub raw, when outside the repo without MCP):** `https://raw.githubusercontent.com/slim-gears/vibeshaper/main/DSL_SPEC.md`

> **Do NOT explore source or unrelated files:** `DSL_SPEC.md` (and `get_dsl_spec`) is auto-generated from all registered `features/`, `features/entities/`, and `shapes/` plugins and is 100% self-contained (including every shape macro's keys, presets, coordinate frame, and edge selector options). Do **not** list directories or read `VibeShaper/*.py`, `features/*.py`, `shapes/*.py`, `examples/*.json`, or unrelated `.json` files in the workspace unless the user explicitly asks to inspect or edit them.

## If `vibeshaper-fusion360` MCP Tools Are Unavailable (First-Time Setup)

The plugin connects to the local VibeShaper add-in running inside Autodesk Fusion (`http://127.0.0.1:18765/mcp`). If the `vibeshaper-fusion360` MCP tools are missing or disconnected when the user wants to build or inspect in Autodesk Fusion:

1. **Explain & ask for explicit permission first** (never download files or modify the user's Autodesk Fusion `AddIns` folder silently):
   - Let the user know that either Autodesk Fusion is not running with the VibeShaper add-in enabled (**Utilities → Add-Ins → VibeShaper → Run**, with **Settings → Services → MCP Server** on), or the Fusion add-in is not installed yet.
   - Offer to either:
     - **Install the latest VibeShaper Fusion add-in automatically** into their Fusion `AddIns` folder (after their explicit confirmation), or
     - **Author the `.json` DSL design offline right now** so they can load it later via **Insert → Insert VibeShaper Design…**.
2. **Only after the user explicitly approves installation**, download and extract the latest release archive (`VibeShaper-<version>.zip`, which already contains a top-level `VibeShaper/` folder) from `https://api.github.com/repos/slim-gears/vibeshaper/releases/latest` into Fusion's `AddIns` directory:
   - **Windows (`%APPDATA%\Autodesk\Autodesk Fusion 360\API\AddIns`):**
     ```powershell
     $addins = Join-Path $env:APPDATA 'Autodesk\Autodesk Fusion 360\API\AddIns'
     New-Item -ItemType Directory -Force -Path $addins | Out-Null
     $rel = Invoke-RestMethod 'https://api.github.com/repos/slim-gears/vibeshaper/releases/latest'
     $asset = $rel.assets | Where-Object { $_.name -like 'VibeShaper-*.zip' } | Select-Object -First 1
     $zip = Join-Path $env:TEMP $asset.name
     Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $zip
     Expand-Archive -Path $zip -DestinationPath $addins -Force
     Remove-Item $zip -Force
     ```
   - **macOS (`~/Library/Application Support/Autodesk/Autodesk Fusion 360/API/AddIns`):**
     ```bash
     ADDINS="$HOME/Library/Application Support/Autodesk/Autodesk Fusion 360/API/AddIns"
     mkdir -p "$ADDINS"
     URL=$(curl -fsSL https://api.github.com/repos/slim-gears/vibeshaper/releases/latest | grep -oE 'https://[^"]+VibeShaper-[^"]+\.zip' | head -n1)
     curl -fsSL "$URL" -o /tmp/VibeShaper.zip && unzip -oq /tmp/VibeShaper.zip -d "$ADDINS" && rm -f /tmp/VibeShaper.zip
     ```
3. **After extracting**, instruct the user to open Autodesk Fusion, press **Shift + S** → **Add-Ins** → select **VibeShaper** → click **Run** (optionally check *Run on Startup*), and then reconnect/refresh the MCP server in Antigravity.

## Live Autodesk Fusion MCP Workflow (`vibeshaper-fusion360`)

When the `vibeshaper-fusion360` MCP tools are available, interact directly with the active Fusion 360 session:

1. **Inspect the active 3D design & pin the target document:**
   - Call `list_documents` or `get_overview` (or `get_current_dsl`) first to get the target **`document_id`** (and **`chat_id`** once a design exists).
   - Always pass **`document_id`** (and **`chat_id`** when updating an existing chat) on every write call (`build_dsl`, `set_parameter`, `sync_dsl`, `import_dsl`). If a write returns `document_mismatch` because the user switched Fusion 360 to another tab, **do not silently overwrite the active document** — either ask the user to switch back or call `activate_document(document_id=...)` if they want you to switch tabs.
   - Use `list_components`, `get_component`, `list_bodies`, `get_body`, `list_sketches`, `get_sketch`, `get_timeline`, `get_feature`, `list_parameters`, `find`, `get_selection`, and `measure` when designing a part that mates with existing bodies in the open document.
2. **Fast parameter tweaks, sync & import:**
   - If the user only wants to adjust dimensions of the currently built VibeShaper part, call `set_parameter` (with `document_id` and `chat_id`) directly instead of rebuilding from scratch.
   - If the user edited parameters, sketches, or features manually in Fusion 360, call `sync_dsl` (with `document_id` and `chat_id`) to pull their changes into the current version's DSL in-place.
   - To adopt an existing manual Fusion 360 component or timeline into a VibeShaper DSL chat, call `import_dsl` (with `document_id`).
3. **Validate & build in Fusion 360:**
   - Call `validate_dsl` (passing either inline `dsl` with optional `base_dir`, or a `.json` file `path`) to verify JSON schema, `"include"` resolution, sketch references, and parameter unit expressions.
   - Call `build_dsl` (with `document_id`, plus either inline `dsl` or a `.json` file `path` — recommended for modular multi-file assemblies using `"include"` — and `chat_id` when iterating on an existing part) to build the design in Fusion 360 inside an atomic transaction (`new_chat: false` to update the targeted chat, or `new_chat: true` to create a separate component). If a CAD operation fails, Fusion automatically rolls back and returns the exact kernel error — fix the DSL and call `build_dsl` again.
4. **Visual verification via 3D viewport capture, custom angles & CT-like sections:**
   - After `build_dsl` succeeds, call `capture_viewport` with `views: ["iso", "front", "right", "top"]` to inspect the rendered 3D model (each view is automatically zoom-fitted before capture).
   - For arbitrary fixed-angle views, pass rotated view objects in `views` (or `rotate` on a section), e.g. `views: [{"view": "front", "rotate": [{"axis": "z", "angle": 35}, {"axis": "x", "angle": -20}]}]` or `{"view": "iso", "rotate": {"z": 90}}`.
   - To inspect internal bores, wall thicknesses, or mating thread clearances, pass `sections` to `capture_viewport` — e.g. `sections: [{"axis": "y", "offset": 0, "view": "front"}]` for a mid-plane cutaway, `sections: [{"axis": "z", "offsets": [5, 15, 25]}]` for specific heights, or `sections: [{"axis": "z", "slices": 4}]` for evenly spaced CT-like slices across the model.
   - Check that all bodies are properly connected, holes/cuts penetrate as intended, and proportions match the user's request. If you spot any geometric defect, refine the DSL and call `build_dsl` again.

## Parametric Design Rules

1. **Read `DSL_SPEC.md` / `get_dsl_spec` once:** Check top-level keys, feature `"op"`s, sketch entity types, shape macros, coordinate conventions, and BOM rules.
2. **Design parametrically:**
   - Put every meaningful dimension and count in `"parameters"` with explicit units (`"40 mm"`, `"45 deg"`, `"4"`).
   - Keep `"timeline"` steps clean and well-structured, but **never sacrifice geometric fidelity or cross-section sampling density** to save steps; prefer documented shape `"op"`s (`bolt_hole`, `vent_grid`, `spur_gear`, `tslot_profile`, bought parts) over hand-drawn geometry where appropriate.
   - **Preserve dimensional homogeneity in `sin`/`cos` expressions:** Always multiply `sin(...)` / `cos(...)` directly by a length parameter in `"parameters"` (e.g., `"dx": "r * cos(angle)"`) rather than defining standalone unitless trig parameters (`"nx": "cos(angle)"`), which the DSL unit inference may treat as `mm` and fail on `mm * mm`. Include a count keyword (`_num`, `_qty`, `_count`) in unitless decimal parameter names (e.g. `"turns_num": "1.65"`).
   - For multi-part designs or mechanisms (e.g. a box and lid, hinge, gearbox, or sub-assembly), define each part (or nested sub-assembly) in `"components"` — or split complex assemblies across modular `.json` files via `"include": "./parts/sub.json"` with optional `"parameters"` overrides — position them via `"instances"` (with `"grounded": true` on the fixed base), and connect moving or fixed parts with `"joints"` (`rigid`, `rigid_group`, `revolute`, `slider`, `cylindrical`, `pin_slot`, `planar`, `ball`, including optional limits and nested `"sub/child"` paths) rather than building everything in the root timeline.
3. **Verify geometry, continuity, and physical constraints before writing JSON:**
   - **Match operations to surface topology (no flat-clipping shortcuts):** Every operation has an intrinsic coordinate frame (`extrude` is linear, `coil` is constant-radius cylindrical, `revolve` is axisymmetric). Never force a constant-radius or planar primitive directly onto a variable-radius or doubly-curved surface:
     - *Contoured / twisted / helical features on variable-radius surfaces* (e.g. sinusoidal ribs, flutes, or faded channels): Draw the true contoured cross-section (`profile` with `spline` points at valley, mid, and crest radii) across enough intermediate `loft` offset planes (angular step $\le 30^\circ$ between sections, plus dedicated sections across fade/transition zones) so the loft hugs the curved surface without chordal dipping (`cos(Δθ/2)`) inside the core body. Never approximate rounded/contoured ribs by extruding or lofting flat blocks and shaving their tops off with a `revolve` envelope cut, which produces flat-topped facets and sharp steps.
     - *Flush-trimmed slots or flat-crested fins*: Intersecting orthogonal operations (e.g. patterning a tool body and trimming with bounding envelope and inner cavity cuts) is appropriate only when the outer surface of the feature is genuinely meant to be flush with an axisymmetric surface of revolution.
   - **Maintain form continuity ($C^0$/$C^1$) across mating parts:** Adjacent components that share an outer silhouette must share exact boundary parameters and matching tangent slopes at their seam rather than stacking mismatched primitives.
   - **Enforce fabrication limits upfront:** Respect the target manufacturing process (e.g. for 3D printing, split parts exceeding a standard ~220–250 mm build plate into repeatable modular `"components"` with joining/routing features).
   - **Drive interfaces from reference hardware:** When designing around off-the-shelf components not covered by built-in shape macros, model their critical envelope and mounting features as reference `"components"` (`"whole": true` in `"bom"`) and derive all mating bores, counterbores, and clearances parametrically from them.
4. **Include BOM metadata when helpful:**
   - Set `"material"` on custom fabricated `"components"`.
   - On `bolt_hole` joints, add `"screw"` on **one side of the joint only** to avoid double-counting fasteners.
   - Add explicit `"bom"` entries (with `"whole": true` if a component represents a purchased part) when needed.
5. **Validate before presenting:**
   - Ensure the output is strict JSON (no comments, no trailing commas).
   - Prefer `validate_dsl` (or `build_dsl` when building live in Fusion 360) via the `vibeshaper-fusion360` MCP server.
   - If running offline without MCP and a local `VibeShaper` checkout and Python are available, run a single validation command on your generated JSON:
     ```powershell
     python -c "import sys, json; sys.path.insert(0, 'VibeShaper'); import dsl, bom; d = json.load(open('design.json', encoding='utf-8')); dsl.validate(d); bom.collect(d); print('ok')"
     ```

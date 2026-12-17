# Style-copy, folder previews, and absolute by-light Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add optional-reference style-copy mode, previews for folder presets, and Bright/Low Light variants for absolute mode.

**Architecture:** Reuse the measurement/curve/HSL math in `make_preset.py`, adding a base-weight parameter and a reusable file preview. `folder_presets.py` gets a third mode and shares light-splitting helpers across absolute and style-copy modes.

**Tech Stack:** Python 3, NumPy, Pillow, existing built-in `--selftest` suites.

**Spec:** `docs/superpowers/specs/2026-12-17-style-copy-preview-by-light-design.md`

## Global Constraints

- Do not add dependencies.
- Keep existing default outputs unchanged: `estimate_basic_sliders` default `base_weight=0.70`; `hsl_sliders` default `bias_weight=1.0`.
- Do not commit; the worktree has existing user changes.
- Keep tests inside the existing script `selftest()` functions.

## Review Focus

- `estimate_basic_sliders(..., base_weight=0.0)` must use zero hand-tuned base.
- Reference values outside `0..1` and invalid flag combinations must exit before writing files.
- Previews for absolute presets must handle the single master curve, not only RGB curves.
- A light slice smaller than `--min-photos` must be skipped, not crash on an empty profile.
- `--style-copy` with one style folder and no reference must still work.

---

### Task 1: Base weight and preview file helper in `make_preset.py`

**Files:**
- Modify: `make_preset.py` (`estimate_basic_sliders`, `hsl_sliders`, `preview`, `selftest`)

**Interfaces:**
- Produces: `estimate_basic_sliders(style_q, ref_q, strength, base_weight=0.70)`
- Produces: `hsl_sliders(style_imgs, ref_imgs, curves, strength, bias_weight=1.0)`
- Produces: `hsl_neutral(style_imgs, strength, bias_weight=1.0)`
- Produces: `preview_file(img_path, curves, out)`

- [ ] **Step 1: Add failing selftests in `make_preset.selftest`**
  - Assert default `estimate_basic_sliders` still matches old shape and `base_weight=0.0` removes fixed base contribution (for a bright-highlight synthetic pair, `Texture` is `0` at weight 0, `4` at 0.7).
  - Assert `hsl_sliders(style, style, identity_rgb, 1.0, bias_weight=0.0)` has no nonzero values.
  - Create a temp PNG, call `preview_file(path, [master_curve], out)` and `preview_file(path, [rgb_curve]*3, out2)`, assert both JPGs exist and are nonempty.
- [ ] **Step 2: Run `python3 make_preset.py --selftest` and confirm failures** (unexpected keyword / missing function).
- [ ] **Step 3: Implement**
  - `blend(base, delta, lo, hi) = float(np.clip(base * base_weight + delta * (1 - base_weight), lo, hi) * strength)`.
  - `hsl_sliders`: add `bias_weight=1.0`; multiply bias values by `bias_weight` before adding to measured dict. Keep single `* strength` in return.
  - `hsl_neutral(style_imgs, strength, bias_weight=1.0)`: compute mean band stats of style images; baseline per band `(sat=0.30, hue=0.0, lum=0.50)`; use same saturation/hue/lum formulas and biases as `hsl_sliders`.
  - `preview_file(img_path, curves, out)`: load thumbnail, if `curves` is a list of `(x, y)` tuples use it for all 3 channels, else use RGB triple; apply curves and save side-by-side JPG. `preview(ref_dir, curves, out)` calls `preview_file(list_images(ref_dir)[0], curves, out)`.
- [ ] **Step 4: Run selftest; expect `selftest ok`.**

### Task 2: Style-copy mode and optional reference in `folder_presets.py`

**Files:**
- Modify: `folder_presets.py` (`main`, new helpers, imports, selftest)

**Interfaces:**
- Consumes: `estimate_basic_sliders(..., base_weight)`, `hsl_sliders(..., bias_weight)`, `hsl_neutral(...)`, `preview_file(...)`, `mean_quantiles`, `load_dir`.
- Produces: `neutral_quantiles() -> np.ndarray` shape `(11, 3)`
- Produces: `write_style_preset(name, style_imgs, ref_imgs, strength, base_weight, out_dir, preview_img=None)`
- Produces: CLI `--style-copy`, `--reference DIR`, `--base-weight FLOAT` (default `0.0`).

- [ ] **Step 1: Add failing selftests in `folder_presets.selftest`**
  - Assert `main(src, out, style_copy=True, reference=ref_dir, preview=True)` writes `.xmp` and `_preview.jpg` for each style folder.
  - Assert `main(src, out, style_copy=True)` without reference writes `.xmp`.
  - Assert single style folder works in style-copy mode.
  - Assert invalid `reference` without `style_copy`, `style_copy` with `absolute`, and `base_weight=1.5` raise `SystemExit`.
- [ ] **Step 2: Run `python3 folder_presets.py --selftest` and confirm failures.**
- [ ] **Step 3: Implement**
  - `neutral_quantiles`: `vals = np.clip(np.array(Q, float) / 100.0 * 255.0, 0, 255); np.stack([vals]*3, axis=1)`.
  - `write_style_preset`: `style_q = mean_quantiles(style_imgs)`; with reference use `ref_q = mean_quantiles(ref_imgs)` and `hsl_sliders(...)`; without use `neutral_quantiles()` and `hsl_neutral(...)`. `bias_weight = min(1.0, base_weight / 0.70)`. Write XMP, print, optional preview.
  - `main`: add args `reference=None, style_copy=False, base_weight=0.0, preview=False` at end of signature. Validate before `os.makedirs`: `min_photos >= 1`, `base_weight` in `[0, 1]`, `absolute` xor `style_copy` not both, `reference` only with `style_copy`. Load reference once with `load_dir(reference)` when supplied. Style-copy branch loops folders, writes normal preset, and with `by_light` splits each folder by median luminance and writes slices with enough photos.
  - Add argparse flags and pass them to `main`.
- [ ] **Step 4: Run selftest; expect `selftest ok`.**

### Task 3: Absolute `--by-light` and previews in all folder modes

**Files:**
- Modify: `folder_presets.py` (`write_absolute_preset`, `write_relative_preset`, `run_relative`, absolute branch, selftest)

**Interfaces:**
- Produces: `split_light(imgs) -> dict[str, dict[str, np.ndarray]]`
- `write_absolute_preset(..., preview_img=None)`; `write_relative_preset(..., preview_img=None)`

- [ ] **Step 1: Add failing selftests**
  - With two folders each containing one dark and one bright image, run `main(src, out, absolute=True, by_light=True, preview=True)` and assert normal + `- Bright Light` + `- Low Light` `.xmp` and `_preview.jpg` files exist.
  - Assert `--by-light` with `absolute` no longer exits.
- [ ] **Step 2: Run selftest and confirm failure** (`--by-light only applies to relative mode`).
- [ ] **Step 3: Implement**
  - `split_light(imgs)`: compute per-image median luminance (`np.percentile(px, 50, axis=0).mean()`), split at folder median, return both `LIGHTS` dicts. Reuse for absolute and style-copy.
  - Remove absolute+by-light rejection. In absolute branch: write normal presets via a helper; if `by_light`, for each light compute slices with `len >= min_photos`, compute chars per folder, use `mean_character` of that light's folder chars as ref, write `f'{pretty(d)} - {lt}'` variants.
  - Pass preview image path `os.path.join(src, d, first_filename)` into write functions. In relative `run_relative`, add `src` and `preview` parameters; add preview path to each job (all-folder, by-light, group) and pass to `write_relative_preset`.
  - Preview output path: `os.path.splitext(preset_path)[0] + '_preview.jpg'`; call `preview_file` only when preview requested.
- [ ] **Step 4: Run selftest; expect `selftest ok`.**

### Task 4: Documentation and end-to-end check

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Update README**
  - Add `--style-copy` mode row and example command with optional `--reference`.
  - Document `--reference`, `--base-weight`, `--preview`, and absolute/style-copy `--by-light`.
  - Note curve-only preview approximation and neutral fallback warning.
- [ ] **Step 2: Run full checks**
  - `python3 make_preset.py --selftest`
  - `python3 folder_presets.py --selftest`
  - Temp-dir CLI smoke test: style-copy with reference + preview + by-light; style-copy without reference; absolute by-light.
- [ ] **Step 3: Check `git status --short`; ensure no temp files in repo.**

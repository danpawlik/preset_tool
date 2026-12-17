# preset_tool

Generate Lightroom presets (`.xmp`) from sample photos.

Two scripts:

- **`make_preset.py`** — make *your* photos look like a set of style photos (style → reference).
- **`folder_presets.py`** — one preset per sub-folder of a samples directory (one folder = one phone / camera / film look).

Presets work in **Lightroom Classic**, **Lightroom (cloud)** and **Adobe Camera Raw**, on RAW and JPEG.

---

## Requirements

Python 3 + `numpy` + `Pillow`:

```bash
pip install --user numpy pillow
```

---

## Quick start (recommended)

Put sample JPEGs into folders (one look per folder), then:

```bash
# One solid preset per folder (character-based)
python3 folder_presets.py ./samples ./presets --absolute -s 0.95
```

Import the `.xmp` files in Lightroom: **Develop → Presets → + → Import Presets**.

Use the **Amount** slider to soften the effect if needed.

---

## make_preset.py

Build a single preset that pushes reference photos toward a style set.

```bash
python3 make_preset.py STYLE_DIR REFERENCE_DIR -n "My Look" [-o out.xmp] [-s STRENGTH] [--preview]
```

| Argument | Meaning |
|----------|---------|
| `STYLE_DIR` | Photos with the look you want (min. 1 — a single original + preset-applied pair is enough) |
| `REFERENCE_DIR` | Photos from the camera you’ll apply the preset to (min. 1) |
| `-n, --name` | Preset name in Lightroom |
| `-o, --out` | Output file (default: `<name>.xmp`) |
| `-s, --strength` | Scale all adjustments (`0.7` softer, `1.2` stronger; default `1.0`) |
| `--preview` | Save a before/after JPG (tone curves only) |
| `--selftest` | Run built-in checks and exit |

Examples:

```bash
# Make your Pixel photos look like Vivo shots
python3 make_preset.py ~/photos/vivo_samples ~/photos/my_pixel -n "Vivo Look" -s 0.9

# Softer + preview
python3 make_preset.py ~/photos/vivo_samples ~/photos/my_pixel -n "Vivo Soft" \
    -s 0.7 -o ~/presets/vivo_soft.xmp --preview
```

**Tip:** Similar scenes in both folders work best. Very different content (flowers vs night city) is often mistaken for “style”.

What it writes:

- Basic tone (Exposure, Contrast, Highlights, Shadows, Whites, Blacks, Texture, Clarity, Vibrance, Dehaze) with a photographic base inspired by hand-tuned phone looks
- Soft HSL (±12)
- RGB tone curves
- Mild sharpening / noise reduction, split toning, vignette and grain

---

## folder_presets.py

Generate presets for every sub-folder under a samples directory.

```bash
python3 folder_presets.py SAMPLES_DIR OUT_DIR [options]
```

Presets are written flat into `OUT_DIR` (relative-mode files carry a `(Folder_Looks)` suffix).

### Modes

| Mode | Flag | What you get |
|------|------|----------------|
| **Absolute** (recommended for a shared look) | `--absolute` | One character-based preset per folder: a shared photographic base plus how this folder differs from the other folders. Best for “give me the Vivo look”. |
| **Style-copy** (closest per-folder copy) | `--style-copy` | One preset per folder measured against `--reference` camera photos, or a synthetic neutral baseline when no reference is given. Best for copying each folder’s own style. |
| **Relative** (default without `--absolute`/`--style-copy`) | — | One preset per folder vs the **average of all folders**. Useful to compare phones. |
| **By light** (optional) | `--by-light` | Also generates Bright Light / Low Light variants (relative, absolute, and style-copy modes). Off by default. |

### Options

| Argument | Meaning |
|----------|---------|
| `--absolute` | Character-based absolute look per folder |
| `--style-copy` | Copy each folder style closely, with optional `--reference` |
| `--reference DIR` | `--style-copy`: photos from the camera you apply presets to (optional) |
| `--base-weight FLOAT` | `--style-copy`: hand-tuned base weight `0..1` (default `0` = pure measured; `0.7` = old heavy base blend) |
| `--preview` | Write a side-by-side `<preset>_preview.jpg` for every generated preset (curves only) |
| `--by-light` | Also create Bright / Low Light variants for relative, absolute, and style-copy modes |
| `--no-groups` | Skip combined presets for name prefixes (`vivo_300` + `vivo_500` → `Vivo`) |
| `--min-photos N` | Minimum photos per folder (default 1) |
| `-s, --strength` | Scale adjustments (default `1.0`) |
| `--character G` | `--absolute`: how strongly each folder differs from the others (`0` = identical base preset for every folder, default `1.0`) |
| `--exclude NAME ...` | Ignore folders or filenames |
| `--selftest` | Run checks and exit |

Examples:

```bash
# Recommended: one good preset per phone
python3 folder_presets.py ./samples ./presets --absolute -s 0.9

# Closest style copy, with optional reference camera photos, previews and light variants
python3 folder_presets.py ./samples ./presets --style-copy \
    --reference ./my_camera_photos -s 0.95 --by-light --preview

# Style copy without a reference folder (neutral baseline fallback)
python3 folder_presets.py ./samples ./presets --style-copy --preview

# Relative comparison between phones (no light split)
python3 folder_presets.py ./samples ./presets -s 0.9

# Relative + optional Bright/Low Light variants
python3 folder_presets.py ./samples ./presets -s 0.9 --by-light

# Exclude junk
python3 folder_presets.py ./samples ./presets --absolute -s 0.9 \
    --exclude presets trash.jpg
```

### How style-copy works

1. Treats every sub-folder as an independent target style.
2. With `--reference`, measures curves, HSL, and basic sliders from each style folder against the same reference photos.
3. Without `--reference`, uses linear neutral percentiles for tone and a fixed neutral colour baseline for HSL. This is riskier than reference matching; lower `-s` or raise `--base-weight` if it looks too strong.
4. Adds Bright / Low Light variants when `--by-light` is set, splitting each folder at its own median luminance and skipping slices below `--min-photos`.
5. Writes `<name>_preview.jpg` next to each preset when `--preview` is set; previews approximate curves only.

### How absolute mode works

1. Measures the character of the folder (mid brightness, shadow / highlight levels, tonal spread, saturation).
2. Starts from a photographic base (Test_Pictures reference look: controlled shadows and highlights, mild contrast).
3. The set's absolute brightness shifts Exposure (a dark sample set gets a lower exposure);
   each folder's difference from the **average of all folders** adds small offsets that
   `--character` scales. With a single folder you still get the brightness correction.
4. Adds reference HSL plus per-folder saturation offsets (±5), a gentle S-curve per RGB channel,
   mild midtone color grading for the set's warmth, light split toning, vignette and grain —
   no sharpening or noise reduction block, so your camera defaults stay untouched.

It does **not** compare to a linear “neutral” (that used to reverse JPEG processing and looked bad).
Because the folder differences are measured against the other folders, adding or removing a folder changes the offsets.

### How relative mode works

1. Builds a median profile per folder (outliers dropped).
2. Compares each folder to the average of all folders.
3. Writes basic tone (blended with the same photographic base), soft HSL and RGB curves.
4. Optionally (`--by-light`) splits scenes by median luminance into Bright / Low Light.

---

## Installing presets in Lightroom

**Lightroom Classic:** Develop → Presets panel → `+` → Import Presets → select the `.xmp` files.

Generated presets support the **Amount** slider — lower it if the look is too strong.

---

## Tips for better results

1. **Prefer `--absolute`** when you want “the look of this phone”.
2. **8–15 similar, good photos** per folder beat 40 mixed scenes.
3. Avoid mixing night city, green forests and studio portraits in one folder if you can.
4. Start with `-s 0.85`–`0.95`; raise only if the look feels too weak.
5. Bright / Low Light split is optional — for most phone JPEG looks one preset is enough.

---

## Limitations

- Automatic presets will rarely match a carefully hand-tuned preset on a curated set of images.
- HSL scales are approximate; use Amount or `-s` if colours feel strong.
- Only global tone/colour is modelled — not local HDR, skin smoothing or phone-specific sharpening.
- Relative presets change if you add/remove folders (they are relative to the average).
- `--preview` approximates curves only; it is not a full Lightroom render.
- Style-copy without `--reference` uses a neutral baseline and can look harsher than reference matching.

---

## Self-tests

```bash
python3 make_preset.py --selftest
python3 folder_presets.py --selftest
```

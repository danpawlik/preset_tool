# Style-copy mode, folder previews, and absolute by-light

## Goal

`folder_presets.py` can generate per-folder presets that copy each folder's style as closely as possible, with an optional reference camera folder. It also gets previews for every generated preset and Bright/Low Light variants in absolute mode.

## Command

```bash
python3 folder_presets.py SAMPLES OUT --style-copy [--reference REF_DIR] \
    [-s 0.95] [--base-weight 0.7] [--by-light] [--preview]
```

## Behaviour

- **`--style-copy`:** new mode. Each subfolder of `SAMPLES` is an independent target style.
  - With `--reference REF_DIR`: compare every style folder against the same reference photos. Use per-folder RGB curves, measured HSL, and basic sliders.
  - Without `--reference`: compare each folder's tone against synthetic neutral quantiles (linear 0–255) and colour against a neutral per-band baseline (saturation 0.30, hue offset 0, value 0.50). Riskier, per the README neutral-mode warning.
  - `--base-weight` in `[0, 1]`, default `0`. `0` means pure measured match; `0.7` blends the fixed hand-tuned basic base like the old `make_preset` default. Fixed HSL biases scale with `min(1, base_weight / 0.7)`.
- **`--reference`:** only valid with `--style-copy`. Optional.
- **`--preview`:** for every written preset, write `<preset>_preview.jpg` next to it. Apply the preset curves to one sample photo from the folder/slice. Curves only, same limitation as `make_preset.py --preview`. Supports RGB curves and single master curve.
- **`--by-light`:** works in relative mode (unchanged), `--absolute`, and `--style-copy`. Split each folder at its own median photo luminance into `Bright Light` and `Low Light`; emit `<Name> - <Light>.xmp` when the slice has at least `--min-photos` photos. Normal preset is still written.
  - Absolute light variants compute their own folder average for character offsets per light.
  - Style-copy light variants compare the slice against the full reference set (or neutral fallback).
- **Validation:** `--style-copy` and `--absolute` are mutually exclusive. `--reference` requires `--style-copy`. `--base-weight` must be `0..1`.

## Compatibility

Existing `--absolute` (without `--by-light`), relative, and `make_preset.py` behaviour stay unchanged. `estimate_basic_sliders` keeps its old 70/30 blend when `base_weight` is not passed.

## Files

- `make_preset.py`: add `base_weight` to `estimate_basic_sliders`; add `bias_weight` to `hsl_sliders`; add neutral HSL helper; add `preview_file` and make `preview` delegate to it.
- `folder_presets.py`: implement `--style-copy`, `--reference`, `--base-weight`, `--preview`, absolute `--by-light`; update selftests.
- `README.md`: document new mode and options.

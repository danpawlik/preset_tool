#!/usr/bin/env python3
"""Derive Lightroom presets for every sub-folder of a samples directory.

Absolute mode is character-based (matches the Test_Pictures reference look):
- Base: Shadows +35, Highlights -30, Contrast +12, Vibrance +10, nudged by measured character
- Mild contrast S-curve per RGB channel on an identity master point curve
- Reference HSL plus per-folder saturation offsets (±5); set warmth -> mild midtone grading
- Split toning + vignette + grain (no sharpening/NR)
- Measured character: absolute set brightness (Exposure slope 1/200) plus offsets
  vs the average folder; Exposure stays within -0.35..+0.40

Usage:
  python3 folder_presets.py SAMPLES_DIR OUT_DIR --absolute -s 0.95
  python3 folder_presets.py SAMPLES_DIR OUT_DIR --style-copy [--reference REF_DIR] -s 0.95
  python3 folder_presets.py SAMPLES_DIR OUT_DIR -s 0.9
  python3 folder_presets.py SAMPLES_DIR OUT_DIR -s 0.9 --by-light --preview
"""
import argparse, os, re, sys
import warnings
import numpy as np
warnings.filterwarnings('ignore', 'All-NaN')

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_preset import (
    BANDS, load, list_images, band_stats, channel_curves, apply_curves,
    xmp, Q, estimate_basic_sliders, HSL_LIMIT, BASE,
    mean_quantiles, hsl_sliders, hsl_neutral, preview_file, load_dir
)

LIGHTS = ['Bright Light', 'Low Light']
NB = len(BANDS)


def pretty(name):
    return ' '.join(w if w.isupper() else w.capitalize()
                    for w in re.split(r'[_\-\s]+', name) if w)


def group_of(name):
    return re.split(r'[_\-]', name, maxsplit=1)[0]


def features(px):
    return np.percentile(px, Q, axis=0).ravel()


def robust_keep(F, names, label, z=3.5):
    T = F[:, :33]
    med = np.median(T, 0)
    mad = np.median(np.abs(T - med), 0) * 1.4826 + 1
    score = np.mean(np.abs(T - med) / mad, 1)
    keep = score < z
    for n, s in zip(np.array(names)[~keep], score[~keep]):
        print(f'  [{label}] ignoring outlier {n} (score {s:.1f})')
    return F[keep]


def analyse_character(imgs):
    qs = [np.percentile(im, Q, axis=0) for im in imgs]
    q = np.mean(qs, axis=0)
    lum = q.mean(axis=1)
    deep, shad, mid, high, whit = lum[1], lum[2], lum[5], lum[8], lum[9]
    shadow_lift = max(0, 40 - shad)
    highlight_rolloff = max(0, high - 200)
    # Use median of per-image mids so one dark night shot doesn't dominate
    per_mid = [np.percentile(im, 50, axis=0).mean() for im in imgs]
    mid_bright = float(np.median(per_mid) - 128)
    warmth = float(q[5, 0] - q[5, 2])
    sats = []
    for im in imgs:
        mx, mn = im.max(1), im.min(1)
        s = np.where(mx > 30, (mx - mn) / np.maximum(mx, 1), 0)
        mid_mask = (im.mean(1) > 60) & (im.mean(1) < 200)
        if mid_mask.any():
            sats.append(s[mid_mask].mean())
    mean_sat = float(np.mean(sats)) if sats else 0.3
    bs = [band_stats(im) for im in imgs]
    bands = {b: float(np.median([x[b][0] for x in bs if b in x])) for b in BANDS
             if sum(b in x for x in bs) >= 2}  # median saturation per HSL band
    return dict(lum=lum, q=q, shadow_lift=shadow_lift, highlight_rolloff=highlight_rolloff,
                mid_bright=mid_bright, warmth=warmth, mean_sat=mean_sat, bands=bands,
                deep=deep, shad=shad, mid=mid, high=high, whit=whit, n=len(imgs))


def character_offsets(char, ref, gain=0.5):
    """How this folder differs from the average folder, as slider offsets on top of BASE.

    Without this every --absolute preset is just BASE (the same file for every folder).
    ponytail: linear gains are hand-picked (levels -> slider points); tune via --character.
    """
    g = gain
    spread = (char['high'] - char['shad']) - (ref['high'] - ref['shad'])
    basic = {
        'Exposure2012': (char['mid_bright'] - ref['mid_bright']) / 200 * g,
        'Shadows2012': (char['shad'] - ref['shad']) * 0.4 * g,
        'Highlights2012': (char['high'] - ref['high']) * 0.4 * g,
        'Contrast2012': spread * 0.5 * g,
        'Vibrance': (char['mean_sat'] / max(ref['mean_sat'], 1e-6) - 1) * 100 * 0.8 * g,
        'Clarity2012': spread * 0.15 * g,
        'Texture': spread * 0.10 * g,
    }
    # per-band saturation vs the average folder, capped at ±5 so colours stay recognisable
    hsl = {f'SaturationAdjustment{b}': float(np.clip((v / max(ref['bands'][b], 1e-6) - 1) * 15 * g, -5, 5))
           for b, v in char['bands'].items() if ref['bands'].get(b)}
    return basic, hsl


def mean_character(chars):
    keys = ['mid_bright', 'shad', 'high', 'warmth', 'mean_sat']
    ref: dict = {k: float(np.mean([c[k] for c in chars])) for k in keys}
    ref['bands'] = {b: float(np.mean([c['bands'][b] for c in chars if b in c['bands']]))
                    for b in BANDS if any(b in c['bands'] for c in chars)}
    return ref


def absolute_basic_sliders(char, strength=1.0, offsets=None):
    """BASE plus this folder's offsets from the average folder (see character_offsets)."""
    s = strength
    # Measured character weight (was 0.12/0.22 — too little, presets looked identical)
    w = 0.40 if char['n'] < 6 else 0.55
    off = dict(offsets or {})

    def n(key, delta, lo, hi):
        # offsets scale with strength too, so -s attenuates the whole look
        return float(np.clip((BASE[key] + delta * w + off.get(key, 0)) * s, lo, hi))

    basic: dict = {
        'Contrast2012': int(round(n('Contrast2012', 0, 0, 35))),
        # dark set -> less shadow pull-down, more highlight recovery
        'Highlights2012': int(round(n('Highlights2012',
                                      -char['highlight_rolloff'] * 0.1 - char['mid_bright'] * 0.15,
                                      -55, 5))),
        'Shadows2012': int(round(n('Shadows2012',
                                   char['shadow_lift'] * 0.1 + char['mid_bright'] * 0.1,
                                   5, 55))),
        'Whites2012': int(round(n('Whites2012', -char['mid_bright'] * 0.03, -15, 25))),
        'Blacks2012': int(round(n('Blacks2012', -char['mid_bright'] * 0.06, -25, 10))),
        'Texture': int(round(n('Texture', 0, -5, 20))),
        'Clarity2012': int(round(n('Clarity2012', 0, -5, 22))),
        'Vibrance': int(round(n('Vibrance', 0, 0, 25))),
        'Saturation': int(round(BASE['Saturation'] * s)),
        'Dehaze': int(round(n('Dehaze', 0, 0, 12))),
    }
    # absolute set brightness: dark sample set -> lower exposure (slope 1/200)
    basic['Exposure2012'] = round(float(np.clip(
        (BASE['Exposure2012'] + char['mid_bright'] / 200.0 + off.get('Exposure2012', 0)) * s,
        -0.35, 0.40)), 2)
    return basic


def absolute_hsl(strength=1.0, offsets=None):
    """Test_Pictures reference HSL plus this folder's saturation offsets (±5)."""
    s = strength
    hsl: dict = {
        'HueAdjustmentAqua': int(np.clip(1 * s, -6, 6)),
        'HueAdjustmentBlue': int(np.clip(2 * s, -6, 6)),
        'HueAdjustmentOrange': int(np.clip(-1 * s, -8, 8)),
        'HueAdjustmentYellow': int(np.clip(-1 * s, -8, 8)),
        'LuminanceAdjustmentGreen': int(np.clip(2 * s, -10, 10)),
        'LuminanceAdjustmentOrange': int(np.clip(2 * s, -10, 10)),
        'SaturationAdjustmentGreen': int(np.clip(5 * s, -12, 12)),
        'SaturationAdjustmentOrange': int(np.clip(4 * s, -12, 12)),
        'SaturationAdjustmentYellow': int(np.clip(2 * s, -10, 12)),
    }
    for k, v in (offsets or {}).items():
        hsl[k] = hsl.get(k, 0) + v * s
    return {k: int(np.clip(round(v), -HSL_LIMIT, HSL_LIMIT)) for k, v in hsl.items()}


def absolute_curves(strength=1.0):
    """Single master curve with a shadow lift (vivo_grok style) — the S-curve
    per RGB channel crushed shadows (user verdict on Xiaomi_18 samples)."""
    target = [(0, 11), (40, 38), (95, 95), (170, 172), (230, 232), (255, 255)]
    s = strength
    return [(x, int(round(y * s + x * (1 - s)))) for x, y in target]


# Effects block for --absolute: Test_Pictures reference look (no sharpening/NR)
ABS_EFFECTS = [
    ('SplitToningShadowHue', '210'),
    ('SplitToningShadowSaturation', '3'),
    ('SplitToningHighlightHue', '35'),
    ('SplitToningHighlightSaturation', '3'),
    ('SplitToningBalance', '-5'),
    ('VignetteAmount', '-5'),
    ('PostCropVignetteAmount', '-7'),
    ('PostCropVignetteMidpoint', '50'),
    ('PostCropVignetteFeather', '55'),
    ('GrainAmount', '2'),
    ('GrainSize', '25'),
]


def write_absolute_preset(name, char, ref, strength, gain, out_dir, preview_img=None):
    off_basic, off_hsl = character_offsets(char, ref, gain)
    basic = absolute_basic_sliders(char, strength, off_basic)
    hsl = absolute_hsl(strength, off_hsl)
    curves = absolute_curves(strength)  # single master curve with shadow lift
    # set warmth -> mild midtone grading (Temperature in XMP would force WB=Custom)
    dw = char['warmth']
    extra = {'ColorGradeMidtoneHue': '40' if dw > 0 else '220',
             'ColorGradeMidtoneSat': str(int(np.clip(abs(dw) * 0.25, 0, 8) * strength))}
    desc = f'Absolute character-based look from {char["n"]} photos'
    path = os.path.join(out_dir, name.replace(' ', '_') + '.xmp')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(xmp(name, curves, hsl, basic, desc,
                    extra_attrs=extra, effects=ABS_EFFECTS))
    print('wrote', path)
    print('  Basic:', {k: v for k, v in basic.items() if v != 0 and v != 0.0})
    print('  HSL:', {k: v for k, v in hsl.items() if v})
    print(f'  Character: n={char["n"]}, mid_bright={char["mid_bright"]:+.1f}, warmth={char["warmth"]:+.1f}')
    maybe_preview(preview_img, curves, path)
    return path


def maybe_preview(img_path, curves, preset_path):
    if img_path:
        preview_file(img_path, curves, os.path.splitext(preset_path)[0] + '_preview.jpg')


def neutral_quantiles():
    vals = np.clip(np.array(Q, float) / 100.0 * 255.0, 0, 255)
    return np.stack([vals, vals, vals], axis=1)


def bias_weight(base_weight):
    return min(1.0, base_weight / 0.70)


def mid_lum(px):
    return float(np.percentile(px, 50, axis=0).mean())


def split_light(imgs):
    vals = {k: mid_lum(px) for k, px in imgs.items()}
    split = float(np.median(list(vals.values())))
    return {lt: {k: imgs[k] for k, v in vals.items() if LIGHTS[int(v < split)] == lt}
            for lt in LIGHTS}


def write_style_preset(name, style_imgs, ref_imgs, strength, base_weight, out_dir,
                       preview_img=None):
    style_q = mean_quantiles(style_imgs)
    ref_q = mean_quantiles(ref_imgs) if ref_imgs else neutral_quantiles()
    curves = channel_curves(style_q, ref_q, strength)
    basic = estimate_basic_sliders(style_q, ref_q, strength, base_weight)
    bw = bias_weight(base_weight)
    hsl = (hsl_sliders(style_imgs, ref_imgs, curves, strength, bw) if ref_imgs
           else hsl_neutral(style_imgs, strength, bw))
    source = f'{len(ref_imgs)} reference photos' if ref_imgs else 'neutral baseline'
    desc = f'Style copy from {len(style_imgs)} style photos vs {source}'
    path = os.path.join(out_dir, name.replace(' ', '_') + '.xmp')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(xmp(name, curves, hsl, basic, desc))
    print('wrote', path)
    print('  Basic:', {k: v for k, v in basic.items() if v != 0 and v != 0.0})
    print('  HSL:', {k: v for k, v in hsl.items() if v})
    maybe_preview(preview_img, curves, path)
    return path


def run_style_copy(src, pix, ref_imgs, strength, base_weight, min_photos,
                   by_light, preview, out):
    for d, imgs in pix.items():
        def write(name, slice_imgs):
            first = next(iter(slice_imgs))
            preview_img = os.path.join(src, d, first) if preview else None
            write_style_preset(name, list(slice_imgs.values()), ref_imgs, strength,
                               base_weight, out, preview_img)

        write(pretty(d), imgs)
        if by_light:
            for lt, slice_imgs in split_light(imgs).items():
                if len(slice_imgs) >= min_photos:
                    write(f'{pretty(d)} - {lt}', slice_imgs)


def scan(src, exclude, min_photos):
    pix = {}
    for d in sorted(os.listdir(src)):
        path = os.path.join(src, d)
        if d in exclude or not os.path.isdir(path):
            continue
        imgs = {}
        for f in list_images(path):
            if os.path.basename(f) in exclude:
                continue
            try:
                imgs[os.path.basename(f)] = load(f)
            except Exception as e:
                print(f'skip {f}: {e}', file=sys.stderr)
        if len(imgs) >= min_photos:
            pix[d] = imgs
        elif imgs:
            print(f'skip folder {d}: {len(imgs)} photos, need {min_photos}')
    if len(pix) < 1:
        sys.exit(f'{src}: need at least 1 sub-folder with {min_photos}+ photos')
    return pix


def compute_hsl_relative(sample_px, curves, strength):
    st = [band_stats(px) for px in sample_px]
    rf = [band_stats(apply_curves(px, curves)) for px in sample_px]
    out = {}
    for b in BANDS:
        s = [x[b] for x in st if b in x]
        r = [x[b] for x in rf if b in x]
        if not s or not r:
            continue
        (s_sat, s_hue, s_lum), (r_sat, r_hue, r_lum) = np.mean(s, 0), np.mean(r, 0)
        out[f'SaturationAdjustment{b}'] = (s_sat / max(r_sat, 1e-6) - 1) * 30
        out[f'HueAdjustment{b}'] = (s_hue - r_hue) * 1.0
        out[f'LuminanceAdjustment{b}'] = (s_lum - r_lum) * 50
    for k, v in [('SaturationAdjustmentGreen', 5), ('SaturationAdjustmentOrange', 4)]:
        out[k] = out.get(k, 0) + v
    return {k: int(np.clip(round(v * strength), -HSL_LIMIT, HSL_LIMIT)) for k, v in out.items()}


def write_relative_preset(name, style_q, ref_q, sample_px, strength, out_dir, group, desc,
                          preview_img=None):
    curves = channel_curves(style_q, ref_q, strength)
    basic = estimate_basic_sliders(style_q, ref_q, strength)
    hsl = compute_hsl_relative(sample_px, curves, strength)
    path = os.path.join(out_dir, f'{name} ({group})'.replace(' ', '_') + '.xmp')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(xmp(name, curves, hsl, basic, desc))
    print('wrote', path)
    print('  Basic:', {k: v for k, v in basic.items() if v != 0 and v != 0.0})
    print('  HSL:', {k: v for k, v in hsl.items() if v})
    maybe_preview(preview_img, curves, path)
    return path


def run_relative(pix, feats, strength, out, groups, min_photos, by_light,
                 src=None, preview=False):
    def profile(d, names, label):
        print(f'  {label}: {len(names)} photos')
        return np.nanmedian(robust_keep(np.array([feats[d][k] for k in names]), names, label), 0)

    jobs = []
    prof_all = {d: profile(d, list(feats[d]), f'{d} / all') for d in feats}
    base_all = np.nanmean(list(prof_all.values()), 0)
    for d, p in prof_all.items():
        sample = list(pix[d].values())[::max(1, len(pix[d]) // 8)]
        preview_img = os.path.join(src, d, next(iter(pix[d]))) if preview and src else None
        jobs.append((pretty(d), p, base_all, sample, 'Folder Looks',
                     'Relative vs average of folders', preview_img))

    if by_light:
        def mid(f):
            return f[:33].reshape(11, 3)[5].mean()
        split = np.median([mid(f) for fs in feats.values() for f in fs.values()])
        light = {d: {k: LIGHTS[int(mid(f) < split)] for k, f in fs.items()} for d, fs in feats.items()}
        print(f'  (optional) Bright/Low split at {split:.0f}/255')
        for lt in LIGHTS:
            names = {d: [k for k in feats[d] if light[d][k] == lt] for d in feats}
            prof = {d: profile(d, n, f'{d} / {lt}') for d, n in names.items() if len(n) >= min_photos}
            if len(prof) < 2:
                continue
            base = np.nanmean(list(prof.values()), 0)
            for d, p in prof.items():
                sample = [pix[d][k] for k in names[d]][::2]
                preview_img = os.path.join(src, d, names[d][0]) if preview and src else None
                jobs.append((f'{pretty(d)} - {lt}', p, base, sample, 'Folder Looks',
                             f'Relative {lt}', preview_img))

    if groups:
        grouped = {}
        for d in feats:
            grouped.setdefault(group_of(d), []).append(d)
        grouped = {g: ds for g, ds in grouped.items() if len(ds) > 1}
        for g, ds in grouped.items():
            sample = [px for d in ds for px in list(pix[d].values())[::4]]
            target = np.mean([prof_all[d] for d in ds], 0)
            d0 = ds[0]
            preview_img = os.path.join(src, d0, next(iter(pix[d0]))) if preview and src else None
            jobs.append((f'{pretty(g)} Look', target, base_all, sample, 'Folder Looks',
                         'Group relative', preview_img))

    print()
    for name, t, b, sample, group, desc, preview_img in jobs:
        write_relative_preset(name, t[:33].reshape(11, 3), b[:33].reshape(11, 3),
                              sample, strength, out, group, desc, preview_img)


def main(src, out, exclude=(), groups=True, min_photos=1, strength=1.0,
         absolute=False, by_light=False, character=1.0,
         reference=None, style_copy=False, base_weight=0.0, preview=False):
    if min_photos < 1:
        sys.exit('--min-photos must be at least 1')
    if absolute and style_copy:
        sys.exit('choose either --absolute or --style-copy')
    if reference and not style_copy:
        sys.exit('--reference only applies to --style-copy')
    if not 0.0 <= base_weight <= 1.0:
        sys.exit('--base-weight must be between 0 and 1')
    os.makedirs(out, exist_ok=True)
    pix = scan(src, set(exclude), min_photos)
    print('Folders:', ', '.join(f'{d} ({len(v)})' for d, v in pix.items()))
    by_name = {}
    for d in pix:
        by_name.setdefault(pretty(d), []).append(d)
    dup = {n: ds for n, ds in by_name.items() if len(ds) > 1}
    if dup:
        sys.exit('folders map to the same preset name: ' +
                 '; '.join(f'{n}: {", ".join(ds)}' for n, ds in dup.items()))

    if absolute:
        print('Mode: ABSOLUTE (vivo_grok-biased base + per-folder character)')

        def write_abs_set(folders, suffix=''):
            chars = {d: analyse_character(list(imgs.values()))
                     for d, imgs in folders.items() if len(imgs) >= min_photos}
            if not chars:
                return
            ref = mean_character(list(chars.values()))  # one folder -> offsets 0 -> plain BASE
            for d, char in chars.items():
                imgs = folders[d]
                preview_img = os.path.join(src, d, next(iter(imgs))) if preview else None
                name = pretty(d) + (f' - {suffix}' if suffix else '')
                write_absolute_preset(name, char, ref, strength, character, out, preview_img)

        write_abs_set(pix)
        if by_light:
            splits = {d: split_light(imgs) for d, imgs in pix.items()}
            for lt in LIGHTS:
                write_abs_set({d: parts[lt] for d, parts in splits.items()}, lt)
        return

    if style_copy:
        print('Mode: STYLE-COPY' + (' + by-light' if by_light else ''))
        ref_imgs = load_dir(reference) if reference else None
        run_style_copy(src, pix, ref_imgs, strength, base_weight, min_photos,
                       by_light, preview, out)
        return

    if len(pix) < 2:
        sys.exit('Relative mode needs at least 2 folders. Use --absolute for single-folder sets.')

    print('Mode: RELATIVE' + (' + by-light' if by_light else ''))
    feats = {d: {k: features(v) for k, v in imgs.items()} for d, imgs in pix.items()}
    run_relative(pix, feats, strength, out, groups, min_photos, by_light, src, preview)


def selftest():
    assert pretty('vivo_300_pro') == 'Vivo 300 Pro'
    rng = np.random.default_rng(0)
    # mix dark + bright
    fake = [rng.uniform(10, 80, (3000, 3)) for _ in range(2)]
    fake += [rng.uniform(40, 220, (3000, 3)) for _ in range(2)]
    char = analyse_character(fake)
    basic = absolute_basic_sliders(char, 1.0)
    assert basic['Shadows2012'] >= 20
    assert basic['Highlights2012'] <= -15
    assert basic['Exposure2012'] > -0.2  # must not go strongly negative
    curves = absolute_curves(1.0)
    assert curves[1] == (40, 38)  # shadow lift, not crushed
    assert all(x == y for x, y in absolute_curves(0.0))  # strength 0 -> identity

    # different folders must give different presets (regression: every file was ~BASE)
    dark = analyse_character([rng.uniform(5, 120, (3000, 3)) * [1.0, 0.95, 0.9] for _ in range(4)])
    bright = analyse_character([rng.uniform(60, 250, (3000, 3)) * [0.9, 0.95, 1.0] for _ in range(4)])
    ref = mean_character([dark, bright])
    out = {}
    for name, c in (('dark', dark), ('bright', bright)):
        ob, oh = character_offsets(c, ref, 1.0)
        out[name] = (absolute_basic_sliders(c, 1.0, ob), absolute_hsl(1.0, oh))
    assert out['bright'][0]['Exposure2012'] > out['dark'][0]['Exposure2012'], out
    ob, oh = character_offsets(dark, mean_character([dark]))
    assert not any(ob.values()) and not any(oh.values())  # single folder -> plain BASE
    x = xmp('t', curves, {}, {}, 't', extra_attrs={'GrainAmount': '2'},
            effects=[('GrainAmount', '2')])
    assert x.count('GrainAmount') == 1 and 'Sharpness' not in x

    # relative HSL biases scale once with strength
    gray = [np.full((1000, 3), 128.0)]
    ident = [[(0, 0), (255, 255)]] * 3
    for s in (0.5, 2.0):
        h = compute_hsl_relative(gray, ident, s)
        assert h['SaturationAdjustmentGreen'] == int(np.clip(round(5 * s), -12, 12)), (s, h)
        assert h['SaturationAdjustmentOrange'] == int(np.clip(round(4 * s), -12, 12)), (s, h)

    # features only carries the percentile values used downstream
    assert features(rng.uniform(0, 255, (2000, 3))).shape == (33,)

    # invalid input combinations and path collisions fail before writing
    import contextlib, io, tempfile
    from PIL import Image
    with tempfile.TemporaryDirectory() as d:
        src, out = os.path.join(d, 'samples'), os.path.join(d, 'out')
        for folder in ('vivo_300', 'vivo 300'):
            os.makedirs(os.path.join(src, folder))
            Image.fromarray(rng.integers(0, 255, (80, 80, 3), dtype=np.uint8)).save(
                os.path.join(src, folder, 'a.jpg'))
        for kwargs in ({'min_photos': 0},):
            try:
                with contextlib.redirect_stdout(io.StringIO()), \
                        contextlib.redirect_stderr(io.StringIO()):
                    main(src, out, **kwargs)
                assert False, f'expected SystemExit for {kwargs}'
            except SystemExit:
                pass
        try:
            with contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                main(src, out, absolute=True)
            assert False, 'expected SystemExit for colliding preset names'
        except SystemExit:
            pass

    # style-copy with/without reference, previews, by-light, and validation
    with tempfile.TemporaryDirectory() as d:
        src, ref = os.path.join(d, 'samples'), os.path.join(d, 'ref')
        os.makedirs(ref)
        for i in range(2):
            Image.fromarray(rng.integers(20, 235, (60, 80, 3), dtype=np.uint8)).save(
                os.path.join(ref, f'r{i}.png'))
        for folder in ('vivo_300', 'xiaomi_18'):
            os.makedirs(os.path.join(src, folder))
            Image.fromarray(rng.integers(15, 70, (60, 80, 3), dtype=np.uint8)).save(
                os.path.join(src, folder, 'dark.png'))
            Image.fromarray(rng.integers(180, 245, (60, 80, 3), dtype=np.uint8)).save(
                os.path.join(src, folder, 'bright.png'))
        out1 = os.path.join(d, 'copy_ref')
        with contextlib.redirect_stdout(io.StringIO()):
            main(src, out1, style_copy=True, reference=ref, by_light=True, preview=True)
        for stem in ('Vivo_300', 'Vivo_300_-_Bright_Light', 'Vivo_300_-_Low_Light',
                     'Xiaomi_18', 'Xiaomi_18_-_Bright_Light', 'Xiaomi_18_-_Low_Light'):
            assert os.path.getsize(os.path.join(out1, stem + '.xmp')) > 0, stem
            assert os.path.getsize(os.path.join(out1, stem + '_preview.jpg')) > 0, stem

        out2 = os.path.join(d, 'copy_neutral')
        with contextlib.redirect_stdout(io.StringIO()):
            main(src, out2, style_copy=True)
        assert os.path.getsize(os.path.join(out2, 'Vivo_300.xmp')) > 0

        one = os.path.join(d, 'one')
        os.makedirs(os.path.join(one, 'solo'))
        Image.fromarray(rng.integers(20, 235, (60, 80, 3), dtype=np.uint8)).save(
            os.path.join(one, 'solo', 'a.png'))
        out3 = os.path.join(d, 'copy_one')
        with contextlib.redirect_stdout(io.StringIO()):
            main(one, out3, style_copy=True)
        assert os.path.getsize(os.path.join(out3, 'Solo.xmp')) > 0

        out4 = os.path.join(d, 'abs_light')
        with contextlib.redirect_stdout(io.StringIO()):
            main(src, out4, absolute=True, by_light=True, preview=True)
        for stem in ('Vivo_300', 'Vivo_300_-_Bright_Light', 'Vivo_300_-_Low_Light',
                     'Xiaomi_18', 'Xiaomi_18_-_Bright_Light', 'Xiaomi_18_-_Low_Light'):
            assert os.path.getsize(os.path.join(out4, stem + '.xmp')) > 0, stem
            assert os.path.getsize(os.path.join(out4, stem + '_preview.jpg')) > 0, stem

        out5 = os.path.join(d, 'rel_preview')
        with contextlib.redirect_stdout(io.StringIO()):
            main(src, out5, by_light=True, preview=True)
        for stem in ('Vivo_300_(Folder_Looks)', 'Vivo_300_-_Bright_Light_(Folder_Looks)',
                     'Xiaomi_18_-_Low_Light_(Folder_Looks)'):
            assert os.path.getsize(os.path.join(out5, stem + '.xmp')) > 0, stem
            assert os.path.getsize(os.path.join(out5, stem + '_preview.jpg')) > 0, stem

        for kwargs in ({'reference': ref}, {'style_copy': True, 'absolute': True},
                       {'style_copy': True, 'base_weight': 1.5}):
            try:
                with contextlib.redirect_stdout(io.StringIO()), \
                        contextlib.redirect_stderr(io.StringIO()):
                    main(src, os.path.join(d, 'bad'), **kwargs)
                assert False, f'expected SystemExit for {kwargs}'
            except SystemExit:
                pass
    print('selftest ok')


if __name__ == '__main__':
    if '--selftest' in sys.argv[1:]:
        selftest()
        sys.exit()
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('samples_dir')
    ap.add_argument('out_dir')
    ap.add_argument('--exclude', nargs='+', default=[], metavar='NAME')
    ap.add_argument('--no-groups', action='store_true')
    ap.add_argument('--min-photos', type=int, default=1)
    ap.add_argument('-s', '--strength', type=float, default=1.0)
    ap.add_argument('--absolute', action='store_true',
                    help='One character-based preset per folder (recommended)')
    ap.add_argument('--style-copy', action='store_true',
                    help='Copy each folder style as closely as possible per folder')
    ap.add_argument('--reference', metavar='DIR',
                    help='--style-copy: reference camera photos (optional)')
    ap.add_argument('--base-weight', type=float, default=0.0,
                    help='--style-copy: hand-tuned base weight 0..1 (default 0)')
    ap.add_argument('--preview', action='store_true',
                    help='Write a side-by-side JPG preview for every preset')
    ap.add_argument('--by-light', action='store_true',
                    help='Also generate Bright/Low Light variants')
    ap.add_argument('--character', type=float, default=1.0,
                    help='--absolute: how strongly each folder differs from the others '
                         '(0 = same BASE preset for all, default 1.0)')
    ap.add_argument('--selftest', action='store_true')
    a = ap.parse_args()
    main(a.samples_dir, a.out_dir, a.exclude, not a.no_groups,
         a.min_photos, a.strength, a.absolute, a.by_light, a.character,
         a.reference, a.style_copy, a.base_weight, a.preview)

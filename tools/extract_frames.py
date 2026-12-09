"""Slice the cat sprite sheet into individual, transparent, aligned frames.

Usage:  python extract_frames.py cat_sprite_sheet.png assets/frames

Output:
    <out>/<animation>/<animation>_<n>.png
    <out>/manifest.json

Alignment: within an animation every frame is placed on one shared canvas so that
  * the cat's feet (bottom of the sprite) sit on the canvas bottom edge, and
  * the horizontal centre of the cat's *body* (not its tail) sits on the canvas centre.
That keeps playback steady -- no wobble when the tail swings.

Needs: numpy, scipy, Pillow.  (Only for re-generating frames; the pet itself only needs
the PNGs this produces.)
"""
import json
import os
import sys

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

# name -> (band (x0, y0, x1, y1), frame count, optional approximate cut positions)
# Bands skip the pill-shaped titles and the floating effects (zZ, sparkles, hearts).
ROWS = {
    "idle":    ((480, 55, 1515, 240), 6, [650, 840, 1015, 1190, 1365]),
    "walk":    ((368, 305, 928, 452), 5, None),
    "run":     ((950, 305, 1518, 452), 5, None),
    "sit":     ((18, 530, 512, 705), 4, None),
    "sleep":   ((538, 590, 998, 705), 4, [666, 774, 888]),
    "jump":    ((1020, 520, 1518, 705), 5, None),
    "play":    ((16, 785, 815, 962), 5, None),
    "stretch": ((840, 780, 1518, 962), 5, None),
}

ALPHA_CUT = 200        # the cat is near-opaque; panel + glow are not
MIN_AREA_FRAC = 0.035  # keep props (the yarn ball), drop sparkles / hearts


def feather(alpha):
    a = ndi.gaussian_filter(alpha.astype(np.float32), 0.6)
    return np.clip(a, 0, 255).astype(np.uint8)


def snap_cuts(solid, cuts, x0):
    """Move each approximate cut to the emptiest nearby column."""
    prof = solid.sum(axis=0).astype(float)
    out = []
    for c in cuts:
        lo = max(1, int(c - x0) - 15)
        hi = min(len(prof) - 1, int(c - x0) + 15)
        out.append(lo + int(np.argmin(prof[lo:hi])))
    return out


def cell_mask(band, solid, xa, xb):
    cell = np.zeros_like(solid)
    cell[:, xa:xb] = solid[:, xa:xb]
    bridged = ndi.binary_dilation(cell, structure=np.ones((3, 9)))
    labels, n = ndi.label(bridged)
    if n == 0:
        raise RuntimeError("empty cell")
    areas = ndi.sum(cell, labels, index=np.arange(1, n + 1))
    slices = ndi.find_objects(labels)
    rgb = band[..., :3].astype(np.float32)
    luma = rgb @ np.array([0.299, 0.587, 0.114], np.float32)
    big = int(np.argmax(areas)) + 1
    big_h = slices[big - 1][0].stop - slices[big - 1][0].start

    keep = []
    for i in range(1, n + 1):
        if i == big:
            keep.append(i)
            continue
        if areas[i - 1] < areas.max() * MIN_AREA_FRAC:
            continue
        sl = slices[i - 1]
        h = sl[0].stop - sl[0].start
        comp = labels == i
        if h < 10:                                              # panel border lines
            continue
        if luma[comp & cell].mean() < 110 and h < 0.3 * big_h:  # detached dark shadow blobs
            continue
        keep.append(i)
    member = np.isin(labels, keep) & ndi.binary_dilation(cell)

    # strip the painted ground shadow / grey smudge hugging the feet
    ys, _ = np.nonzero(member)
    y_hi, y_lo = ys.max(), ys.min()
    zone = np.zeros_like(member)
    zone[int(y_hi - 0.17 * (y_hi - y_lo)):, :] = True
    sat = rgb.max(axis=2) - rgb.min(axis=2)
    member &= ~(zone & (sat < 45) & (luma < 200))
    member = ndi.binary_opening(member, structure=np.ones((2, 2)))
    lab2, n2 = ndi.label(ndi.binary_dilation(member, structure=np.ones((3, 9))))
    if n2 > 1:
        a2 = ndi.sum(member, lab2, index=np.arange(1, n2 + 1))
        member &= np.isin(lab2, [i + 1 for i, a in enumerate(a2) if a >= a2.max() * MIN_AREA_FRAC])
    return ndi.binary_fill_holes(member)


def extract_row(sheet, box, count, cuts):
    x0, y0, x1, y1 = box
    band = sheet[y0:y1, x0:x1]
    solid = ndi.binary_opening(band[..., 3] >= ALPHA_CUT)

    if cuts is None:  # automatic: the `count` biggest blobs are the cats
        bridged = ndi.binary_dilation(solid, structure=np.ones((3, 9)))
        labels, n = ndi.label(bridged)
        areas = ndi.sum(solid, labels, index=np.arange(1, n + 1))
        order = np.argsort(areas)[::-1]
        cats = sorted((int(i) + 1 for i in order[:count]),
                      key=lambda c: np.nonzero((labels == c).any(axis=0))[0].mean())
        if len(cats) < count:
            raise RuntimeError("expected %d frames, found %d in %r" % (count, len(cats), box))
        spans = []
        for c in cats:
            xs = np.nonzero((labels == c).any(axis=0))[0]
            spans.append((xs.min(), xs.max()))
        edges = [0] + [(a[1] + b[0]) // 2 for a, b in zip(spans, spans[1:])] + [solid.shape[1]]
    else:
        edges = [0] + snap_cuts(solid, cuts, x0) + [solid.shape[1]]

    frames = []
    for xa, xb in zip(edges, edges[1:]):
        member = cell_mask(band, solid, xa, xb)
        rgba = band.copy()
        rgba[..., 3] = feather(np.where(member, 255, 0))
        ys, xs = np.nonzero(member)
        ya, yb, xl, xr = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        crop = rgba[ya:yb, xl:xr].copy()
        m = member[ya:yb, xl:xr]
        low = m[int(m.shape[0] * 0.45):]           # lower body: stable while the tail swings
        anchor = float(np.nonzero(low)[1].mean())
        frames.append((Image.fromarray(crop, "RGBA"), anchor))
    return frames


def main(src, out):
    sheet = np.array(Image.open(src).convert("RGBA"))
    os.makedirs(out, exist_ok=True)
    manifest = {}
    for name, (box, count, cuts) in ROWS.items():
        frames = extract_row(sheet, box, count, cuts)
        assert len(frames) == count, (name, len(frames))
        half = int(np.ceil(max(max(a, f.width - a) for f, a in frames)))
        w = half * 2
        h = max(f.height for f, _ in frames)
        d = os.path.join(out, name)
        os.makedirs(d, exist_ok=True)
        files = []
        for i, (f, a) in enumerate(frames):
            canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            canvas.alpha_composite(f, (int(round(half - a)), h - f.height))
            p = os.path.join(d, "%s_%d.png" % (name, i))
            canvas.save(p)
            files.append("%s/%s" % (name, os.path.basename(p)))
        manifest[name] = {"frames": files, "size": [w, h]}
        print("%-8s %d frames  canvas %dx%d" % (name, len(frames), w, h))
    with open(os.path.join(out, "manifest.json"), "w") as fh:
        json.dump(manifest, fh, indent=1)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])

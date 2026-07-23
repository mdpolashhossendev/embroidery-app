"""
Core digitizing engine: turns a raster image into an embroidery stitch pattern.

Pipeline:
  1. Downscale image to a working resolution (perf)
  2. Color quantization (k-means) -> N thread colors
  3. Per color: clean mask (morphology) -> find regions -> fill each region
     with a boustrophedon (zig-zag) scan-line fill at a given angle/density
  4. Optional running-stitch outline pass (good for logos/text edges)
  5. Assemble into a pyembroidery EmbPattern (color-grouped, to minimise
     thread/color changes) and export to DST / PES / JEF / EXP / VP3
"""
import io
import tempfile
import os
import numpy as np
import cv2
from pyembroidery import (
    EmbPattern, STITCH, JUMP, TRIM, COLOR_CHANGE, END, write
)

# ---------- helpers ----------------------------------------------------

def _quantize_colors(img_bgr, n_colors):
    Z = img_bgr.reshape((-1, 3)).astype(np.float32)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 0.5)
    n_colors = max(1, min(n_colors, 24))
    _, labels, centers = cv2.kmeans(
        Z, n_colors, None, criteria, 5, cv2.KMEANS_PP_CENTERS
    )
    centers = np.uint8(centers)
    label_map = labels.reshape(img_bgr.shape[:2])
    return centers, label_map


def _generate_fill(mask, angle_deg, row_spacing_px, stitch_len_px):
    """Boustrophedon scan-line fill of a binary mask.
    Returns list of (x, y) points in the mask's original pixel space."""
    h, w = mask.shape
    center = (w / 2.0, h / 2.0)
    M = cv2.getRotationMatrix2D(center, angle_deg, 1.0)
    cos_a = abs(M[0, 0]); sin_a = abs(M[0, 1])
    new_w = int(h * sin_a + w * cos_a) + 2
    new_h = int(h * cos_a + w * sin_a) + 2
    M[0, 2] += (new_w / 2.0) - center[0]
    M[1, 2] += (new_h / 2.0) - center[1]
    rotated = cv2.warpAffine(mask, M, (new_w, new_h), flags=cv2.INTER_NEAREST)
    M_inv = cv2.invertAffineTransform(M)

    row_spacing_px = max(1, int(round(row_spacing_px)))
    stitch_len_px = max(1.0, stitch_len_px)

    stitches = []
    direction = 1
    for y in range(0, new_h, row_spacing_px):
        row = rotated[y]
        xs = np.nonzero(row)[0]
        if len(xs) == 0:
            continue
        # group into contiguous segments (allow a tiny gap of 2px for AA noise)
        segments = []
        start = prev = xs[0]
        for x in xs[1:]:
            if x - prev > 2:
                segments.append((start, prev))
                start = x
            prev = x
        segments.append((start, prev))
        if direction == -1:
            segments = segments[::-1]
        for sx, ex in segments:
            a, b = (sx, ex) if direction == 1 else (ex, sx)
            n_pts = max(2, int(abs(b - a) / stitch_len_px) + 1)
            for t in np.linspace(a, b, n_pts):
                ox = M_inv[0, 0] * t + M_inv[0, 1] * y + M_inv[0, 2]
                oy = M_inv[1, 0] * t + M_inv[1, 1] * y + M_inv[1, 2]
                stitches.append((ox, oy))
        direction *= -1
    return stitches


def _contour_run_stitch(contour, stitch_len_px):
    pts = contour.reshape(-1, 2).astype(np.float32)
    if len(pts) < 2:
        return []
    out = [tuple(pts[0])]
    acc = 0.0
    for i in range(1, len(pts)):
        p0 = np.array(out[-1]); p1 = pts[i]
        seg_len = np.linalg.norm(p1 - p0)
        if seg_len < 1e-6:
            continue
        n = max(1, int(seg_len / stitch_len_px))
        for t in np.linspace(0, 1, n + 1)[1:]:
            out.append(tuple(p0 + (p1 - p0) * t))
    return out


# ---------- main entry ---------------------------------------------------

def image_to_pattern(image_bytes, width_mm=100.0, n_colors=6, density_mm=0.4,
                      angle_deg=45.0, add_outline=True, min_area_px=30,
                      stitch_length_mm=3.0, max_working_dim=450):
    arr = np.frombuffer(image_bytes, np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Could not decode image file")

    h0, w0 = img.shape[:2]
    if max(h0, w0) > max_working_dim:
        s = max_working_dim / max(h0, w0)
        img = cv2.resize(img, (max(1, int(w0 * s)), max(1, int(h0 * s))),
                          interpolation=cv2.INTER_AREA)
    h, w = img.shape[:2]

    centers, label_map = _quantize_colors(img, n_colors)

    px_size_mm = width_mm / w                      # mm per pixel
    row_spacing_px = max(1.0, density_mm / px_size_mm)
    stitch_len_px = max(1.0, stitch_length_mm / px_size_mm)
    outline_stitch_px = max(1.0, 2.0 / px_size_mm)  # ~2mm running stitch

    # order colors by area (largest first) to reduce hopping, keep clusters together
    color_ids = list(range(len(centers)))
    color_ids.sort(key=lambda i: -np.sum(label_map == i))

    pattern = EmbPattern()
    blocks = []          # for preview rendering: [{color:(r,g,b), points:[(x,y)...]}]
    colors_hex = []
    first_block = True
    total_stitches = 0

    kernel = np.ones((3, 3), np.uint8)

    for cid in color_ids:
        mask = np.uint8(label_map == cid) * 255
        if mask.sum() == 0:
            continue
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        contours = [c for c in contours if cv2.contourArea(c) >= min_area_px]
        if not contours:
            continue

        b, g, r = [int(v) for v in centers[cid]]
        color_hex = "#%02x%02x%02x" % (r, g, b)

        color_used = False
        for cnt in contours:
            region_mask = np.zeros_like(mask)
            cv2.drawContours(region_mask, [cnt], -1, 255, thickness=-1)
            region_mask = cv2.bitwise_and(region_mask, mask)

            fill_pts = _generate_fill(region_mask, angle_deg, row_spacing_px, stitch_len_px)
            outline_pts = _contour_run_stitch(cnt, outline_stitch_px) if add_outline else []

            if not fill_pts and not outline_pts:
                continue

            if not first_block:
                pattern.color_change()
            elif not color_used:
                pass  # first ever block, no color change needed before it
            first_block = False
            color_used = True

            block_points = []
            if fill_pts:
                x0, y0 = fill_pts[0]
                pattern.add_stitch_absolute(JUMP, x0 * px_size_mm * 10, y0 * px_size_mm * 10)
                for (x, y) in fill_pts:
                    pattern.add_stitch_absolute(STITCH, x * px_size_mm * 10, y * px_size_mm * 10)
                    block_points.append((x, y))
                    total_stitches += 1
            if outline_pts:
                x0, y0 = outline_pts[0]
                pattern.add_stitch_absolute(JUMP, x0 * px_size_mm * 10, y0 * px_size_mm * 10)
                for (x, y) in outline_pts:
                    pattern.add_stitch_absolute(STITCH, x * px_size_mm * 10, y * px_size_mm * 10)
                    block_points.append((x, y))
                    total_stitches += 1

            blocks.append({"color": (r, g, b), "points": block_points})

        if color_used:
            colors_hex.append(color_hex)

    pattern.end()

    meta = {
        "stitch_count": total_stitches,
        "color_count": len(colors_hex),
        "colors_hex": colors_hex,
        "width_px": w,
        "height_px": h,
        "px_size_mm": px_size_mm,
    }
    return pattern, blocks, meta


def pattern_to_bytes(pattern, fmt):
    fmt = fmt.lower().lstrip(".")
    if fmt not in ("dst", "pes", "jef", "exp", "vp3"):
        raise ValueError(f"Unsupported format: {fmt}")
    with tempfile.NamedTemporaryFile(suffix=f".{fmt}", delete=False) as tf:
        path = tf.name
    try:
        write(pattern, path)
        with open(path, "rb") as f:
            data = f.read()
    finally:
        os.remove(path)
    return data


def render_preview_png(blocks, width_px, height_px, scale=2):
    from PIL import Image, ImageDraw
    W, H = max(1, int(width_px * scale)), max(1, int(height_px * scale))
    img = Image.new("RGB", (W, H), "white")
    draw = ImageDraw.Draw(img)
    for block in blocks:
        color = block["color"]
        pts = [(x * scale, y * scale) for x, y in block["points"]]
        if len(pts) > 1:
            draw.line(pts, fill=color, width=1)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()

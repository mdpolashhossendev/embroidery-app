import base64
import traceback

from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .digitizer import image_to_pattern, pattern_to_bytes, render_preview_png

app = FastAPI(title="AI Embroidery Digitizer API", version="1.0.0")

# Allow the static frontend (any origin) to call this API.
# Tighten this to your real frontend domain before going to production.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

MAX_UPLOAD_BYTES = 15 * 1024 * 1024  # 15 MB
ALLOWED_FORMATS = {"dst", "pes", "jef", "exp", "vp3"}


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/convert")
async def convert(
    file: UploadFile = File(...),
    format: str = Form("dst"),
    mode: str = Form("logo"),          # "logo" | "photo" | "both"
    width_mm: float = Form(100.0),
    n_colors: int = Form(6),
    density_mm: float = Form(0.4),
    angle_deg: float = Form(45.0),
):
    fmt = format.lower().lstrip(".")
    if fmt not in ALLOWED_FORMATS:
        raise HTTPException(400, f"Unsupported format '{format}'. Choose one of {sorted(ALLOWED_FORMATS)}.")

    image_bytes = await file.read()
    if not image_bytes:
        raise HTTPException(400, "Empty file")
    if len(image_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File too large (max 15MB)")

    width_mm = max(10.0, min(width_mm, 400.0))
    density_mm = max(0.2, min(density_mm, 1.5))

    if mode == "photo":
        n_colors = max(n_colors, 10)
        min_area_px, add_outline = 15, False
    elif mode == "both":
        n_colors = max(n_colors, 8)
        min_area_px, add_outline = 20, True
    else:  # logo
        n_colors = max(2, min(n_colors, 8))
        min_area_px, add_outline = 40, True

    try:
        pattern, blocks, meta = image_to_pattern(
            image_bytes,
            width_mm=width_mm,
            n_colors=n_colors,
            density_mm=density_mm,
            angle_deg=angle_deg,
            add_outline=add_outline,
            min_area_px=min_area_px,
        )
        if meta["stitch_count"] == 0:
            raise HTTPException(422, "Could not extract any stitchable regions from this image. Try a simpler image or more colors.")

        file_bytes = pattern_to_bytes(pattern, fmt)
        preview_png = render_preview_png(blocks, meta["width_px"], meta["height_px"])
    except HTTPException:
        raise
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(500, f"Digitizing failed: {e}")

    return {
        "filename": f"design.{fmt}",
        "format": fmt,
        "file_base64": base64.b64encode(file_bytes).decode(),
        "preview_base64": base64.b64encode(preview_png).decode(),
        "stitch_count": meta["stitch_count"],
        "color_count": meta["color_count"],
        "colors_hex": meta["colors_hex"],
        "width_mm": width_mm,
    }

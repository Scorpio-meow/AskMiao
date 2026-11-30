import math
from io import BytesIO
from typing import Callable, Dict
from PIL import Image, ImageOps, UnidentifiedImageError
IMAGE_CONTENT_TYPES: Dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
IMAGE_SIGNATURES = {
    "image/png": [b"\x89PNG\r\n\x1a\n"],
    "image/jpeg": [b"\xff\xd8\xff"],
    "image/webp": [b"RIFF"],
}
class ImageFileError(ValueError):
    pass
def is_image(data: bytes) -> bool:
    return (
        data.startswith(IMAGE_SIGNATURES["image/png"][0])
        or data.startswith(IMAGE_SIGNATURES["image/jpeg"][0])
        or (data.startswith(IMAGE_SIGNATURES["image/webp"][0]) and data[8:12] == b"WEBP")
    )
def within_pixels(max_pixels: int) -> Callable[[int, int], float]:
    return lambda width, height: min(1.0, math.sqrt(max_pixels / (width * height)))
def within_side(max_side: int) -> Callable[[int, int], float]:
    return lambda width, height: min(1.0, max_side / max(width, height))
def png_bytes(data: bytes, fit: Callable[[int, int], float]) -> bytes:
    try:
        with Image.open(BytesIO(data)) as source:
            if source.width * source.height > Image.MAX_IMAGE_PIXELS:
                raise ImageFileError("圖片的像素太多，無法處理")
            factor = fit(source.width, source.height)
            source.draft("RGB", (math.ceil(source.width * factor), math.ceil(source.height * factor)))
            image = ImageOps.exif_transpose(source).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise ImageFileError("無法讀取這張圖片，檔案可能已損毀") from e
    factor = fit(image.width, image.height)
    if factor < 1:
        image = image.resize((max(1, int(image.width * factor)), max(1, int(image.height * factor))), Image.Resampling.LANCZOS)
    buffer = BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()
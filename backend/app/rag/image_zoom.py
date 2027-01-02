import base64
from typing import Any, Dict, List, Optional, Sequence, Tuple
from app import prompts
from app.core.limits import CHAT_ATTACHMENT_EXTRACTION_LIMITS, IMAGE_ZOOM_SIDE, MAX_IMAGE_ZOOMS
from app.core.tool_names import IMAGE_ZOOM_TOOL_NAME
from app.services.conversation_files import ConversationFileError
from app.services.file_builders import extraction_slots, run_file_job
from app.services.image_files import ImageFileError, magnified_region
EDGES = ("left", "top", "right", "bottom")
MIN_REGION_PERCENT = 1
IMAGE_ZOOM_TOOL: Dict[str, Any] = {
    "type": "function",
    "function": {
        "name": IMAGE_ZOOM_TOOL_NAME,
        "description": prompts.ZOOM_IMAGE.format(limit=MAX_IMAGE_ZOOMS),
        "parameters": {
            "type": "object",
            "properties": {
                "image": {"type": "integer", "description": prompts.ZOOM_IMAGE_NUMBER},
                "left": {"type": "number", "description": prompts.ZOOM_LEFT},
                "top": {"type": "number", "description": prompts.ZOOM_TOP},
                "right": {"type": "number", "description": prompts.ZOOM_RIGHT},
                "bottom": {"type": "number", "description": prompts.ZOOM_BOTTOM},
            },
            "required": ["image", *EDGES],
        },
    },
}
def _region(arguments: Dict[str, Any]) -> Optional[Tuple[float, float, float, float]]:
    try:
        left, top, right, bottom = (float(arguments[edge]) for edge in EDGES)
    except (KeyError, TypeError, ValueError):
        return None
    inside = 0 <= left and 0 <= top and right <= 100 and bottom <= 100
    large_enough = right - left >= MIN_REGION_PERCENT and bottom - top >= MIN_REGION_PERCENT
    return (left, top, right, bottom) if inside and large_enough else None
class ImageZoom:
    def __init__(self, data_urls: Sequence[str]):
        self._images = data_urls
        self._zooms = 0
        self._pending: List[Dict[str, Any]] = []
    async def zoom(self, user_id: Optional[int], arguments: Dict[str, Any]) -> Dict[str, Any]:
        number = arguments.get("image", 1)
        if not isinstance(number, int) or not 1 <= number <= len(self._images):
            return {"error": prompts.ZOOM_IMAGE_MISSING.format(count=len(self._images))}
        region = _region(arguments)
        if region is None:
            return {"error": prompts.ZOOM_IMAGE_REGION_INVALID}
        if self._zooms >= MAX_IMAGE_ZOOMS:
            return {"error": prompts.ZOOM_IMAGE_LIMIT.format(limit=MAX_IMAGE_ZOOMS)}
        self._zooms += 1
        try:
            data = base64.b64decode(self._images[number - 1].partition(",")[2])
            magnified = await extraction_slots.run(
                user_id, run_file_job, magnified_region, CHAT_ATTACHMENT_EXTRACTION_LIMITS, data, region, IMAGE_ZOOM_SIDE
            )
        except (ConversationFileError, ImageFileError) as e:
            return {"error": str(e)}
        shown = {edge: round(value, 1) for edge, value in zip(EDGES, region)}
        self._pending += [
            {"type": "text", "text": prompts.ZOOM_IMAGE_CAPTION.format(image=number, **shown)},
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{base64.b64encode(magnified).decode('ascii')}"}},
        ]
        return {"image": number, **shown, "message": prompts.ZOOM_IMAGE_DONE}
    def pending_messages(self) -> List[Dict[str, Any]]:
        content, self._pending = self._pending, []
        return [{"role": "user", "content": content}] if content else []
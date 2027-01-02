import base64
import io
import pytest
from PIL import Image
from app import prompts
from app.core.limits import IMAGE_ZOOM_SIDE, MAX_IMAGE_ZOOMS
from app.rag import agent as agent_module
from app.rag.image_zoom import ImageZoom
from app.services.image_files import magnified_region
from test_agent_guardrails import ScriptedLLM, answer, collect, make_agent, research, tool_call
QUARTER = {"image": 1, "left": 50, "top": 0, "right": 100, "bottom": 50}
def four_colours(kind="PNG", **options):
    image = Image.new("RGB", (400, 200), "red")
    image.paste("blue", (200, 0, 400, 100))
    image.paste("green", (0, 100, 200, 200))
    image.paste("white", (200, 100, 400, 200))
    buffer = io.BytesIO()
    image.save(buffer, kind, **options)
    return buffer.getvalue()
def data_url(data, media_type="image/png"):
    return f"data:{media_type};base64,{base64.b64encode(data).decode()}"
def opened(data):
    return Image.open(io.BytesIO(data)).convert("RGB")
def test_a_region_is_cropped_and_magnified():
    zoomed = opened(magnified_region(four_colours(), (50, 0, 100, 50), 1000))
    assert zoomed.size == (1000, 500)
    assert {zoomed.getpixel(point) for point in ((5, 5), (990, 490), (500, 250))} == {(0, 0, 255)}
    assert opened(magnified_region(four_colours(), (0, 0, 100, 100), 100)).size == (100, 50)
def test_regions_follow_the_orientation_people_see():
    exif = Image.Exif()
    exif[0x0112] = 6
    zoomed = opened(magnified_region(four_colours("JPEG", quality=95, exif=exif), (0, 0, 50, 50), 400))
    red, green, blue = zoomed.getpixel((100, 200))
    assert green > 100 and red < 60 and blue < 60
@pytest.mark.asyncio
@pytest.mark.parametrize("changes", [
    {"image": 0}, {"image": 3}, {"image": "一"}, {"left": -1}, {"right": 101}, {"left": 60, "right": 50}, {"bottom": 0.5},
    {"left": "nan"}, {"right": "inf"}, {"top": None}, {"top": [1]},
])
async def test_regions_outside_the_image_are_refused(changes):
    zoom = ImageZoom([data_url(four_colours())] * 2)
    assert "error" in await zoom.zoom(1, {**QUARTER, **changes})
    assert zoom.pending_messages() == []
@pytest.mark.asyncio
async def test_damaged_images_and_too_many_zooms_are_refused():
    assert "error" in await ImageZoom(["data:image/png;base64,AAAA"]).zoom(1, QUARTER)
    zoom = ImageZoom([data_url(four_colours())])
    results = [await zoom.zoom(1, QUARTER) for _ in range(MAX_IMAGE_ZOOMS + 1)]
    assert ["error" in result for result in results] == [False] * MAX_IMAGE_ZOOMS + [True]
    [message] = zoom.pending_messages()
    assert sum(part["type"] == "image_url" for part in message["content"]) == MAX_IMAGE_ZOOMS
    assert zoom.pending_messages() == []
@pytest.mark.asyncio
async def test_the_magnified_image_follows_the_tool_results(monkeypatch):
    monkeypatch.setattr(agent_module, "_attachment_ocr", lambda: None)
    agent, _ = make_agent(monkeypatch)
    both = tool_call("zoom_image", QUARTER, "c1")
    both["tool_calls"] += tool_call("zoom_image", {**QUARTER, "image": 9}, "c2")["tool_calls"]
    llm = ScriptedLLM([both, answer("藍色")]).install(monkeypatch)
    attachments = [{"filename": "a.png", "file_type": "image/png", "data_url": data_url(four_colours())}]
    events = await collect(research(agent, "右上角是什麼顏色", attachments=attachments))
    assert [t["function"]["name"] for t in llm.chat_tools[0]] == ["zoom_image"]
    *_, first, second, shown = llm.chat_messages[1]
    assert (first["role"], second["role"], shown["role"]) == ("tool", "tool", "user")
    assert prompts.ZOOM_IMAGE_DONE in first["content"] and "base64" not in first["content"] and second["_is_error"] is True
    caption, picture = shown["content"]
    assert caption["text"].startswith("圖片 1") and max(opened(base64.b64decode(picture["image_url"]["url"].split(",")[1])).size) == IMAGE_ZOOM_SIDE
    assert [e["data"]["status"] for e in events if e["event"] == "step_end"] == ["success", "error"]
@pytest.mark.asyncio
async def test_zooming_is_offered_only_with_images(monkeypatch):
    agent, _ = make_agent(monkeypatch)
    llm = ScriptedLLM([tool_call("zoom_image", QUARTER), answer("好")]).install(monkeypatch)
    events = await collect(research(agent, "特休怎麼算"))
    assert llm.chat_tools[0] == []
    assert [e["data"]["status"] for e in events if e["event"] == "step_end"] == ["error"]
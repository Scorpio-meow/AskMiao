from io import BytesIO
import pytest
from PIL import Image
from app.core.limits import ADMIN_UPLOAD_EXTRACTION_LIMITS
from app.services import document_processor, file_preview
from app.services.conversation_files import ConversationFileError
from app.services.document_processor import DocumentProcessor, DocumentRejected
from app.services.file_preview import build_preview, render_pdf_page
def image_bytes(size, image_format, exif=None):
    buffer = BytesIO()
    Image.new("RGB", size, "white").save(buffer, image_format, **({"exif": exif} if exif else {}))
    return buffer.getvalue()
def write(tmp_path, name, data):
    path = tmp_path / name
    path.write_bytes(data)
    return str(path)
def recording_ocr(text="假別：特休"):
    seen = []
    def ocr(png):
        seen.append(Image.open(BytesIO(png)))
        return text
    return ocr, seen
@pytest.mark.parametrize("name, image_format", [("leave.png", "PNG"), ("leave.jpg", "JPEG"), ("leave.jpeg", "JPEG"), ("leave.webp", "WEBP")])
def test_images_are_read_through_ocr(tmp_path, name, image_format):
    ocr, seen = recording_ocr()
    path = write(tmp_path, name, image_bytes((60, 40), image_format))
    result = DocumentProcessor.extract_document(path, "", ADMIN_UPLOAD_EXTRACTION_LIMITS, ocr)
    assert result.text == "假別：特休"
    assert [(image.format, image.size) for image in seen] == [("PNG", (60, 40))]
def test_large_images_are_shrunk_and_phone_photos_are_turned_upright(tmp_path, monkeypatch):
    monkeypatch.setattr(document_processor, "MAX_OCR_PIXELS", 800)
    exif = Image.Exif()
    exif[0x0112] = 6
    ocr, seen = recording_ocr()
    path = write(tmp_path, "photo.jpg", image_bytes((80, 40), "JPEG", exif))
    DocumentProcessor.extract_document(path, "", ADMIN_UPLOAD_EXTRACTION_LIMITS, ocr)
    width, height = seen[0].size
    assert width < height and width * height <= 800
def test_images_need_an_ocr_model(tmp_path):
    path = write(tmp_path, "leave.png", image_bytes((20, 20), "PNG"))
    with pytest.raises(DocumentRejected, match="系統模型"):
        DocumentProcessor.extract_document(path, "", ADMIN_UPLOAD_EXTRACTION_LIMITS, None)
def test_a_text_file_renamed_to_an_image_is_rejected(tmp_path):
    path = write(tmp_path, "fake.png", "這不是圖片".encode("utf-8"))
    with pytest.raises(ValueError, match="標頭"):
        DocumentProcessor.extract_document(path, "", ADMIN_UPLOAD_EXTRACTION_LIMITS, recording_ocr()[0])
def test_a_broken_image_is_rejected(tmp_path):
    path = write(tmp_path, "broken.png", image_bytes((20, 20), "PNG")[:30])
    with pytest.raises(DocumentRejected, match="無法讀取"):
        DocumentProcessor.extract_document(path, "", ADMIN_UPLOAD_EXTRACTION_LIMITS, recording_ocr()[0])
@pytest.mark.parametrize("ocr, reason", [(lambda png: "  ", "沒有從圖片辨識出文字"), (lambda png: 1 / 0, "OCR 失敗")])
def test_empty_or_failed_ocr_rejects_the_image(tmp_path, ocr, reason):
    path = write(tmp_path, "leave.png", image_bytes((20, 20), "PNG"))
    with pytest.raises(DocumentRejected, match=reason):
        DocumentProcessor.extract_document(path, "", ADMIN_UPLOAD_EXTRACTION_LIMITS, ocr)
def test_images_preview_as_a_single_page_within_the_size_limit(monkeypatch):
    monkeypatch.setattr(file_preview, "FILE_PREVIEW_PAGE_MAX_PIXELS", 50)
    data = image_bytes((200, 100), "JPEG")
    assert build_preview("leave.jpg", data, ADMIN_UPLOAD_EXTRACTION_LIMITS, False) == {"type": "pages", "page_count": 1}
    page = Image.open(BytesIO(render_pdf_page(data, 1)))
    assert (page.format, page.size) == ("PNG", (50, 25))
    with pytest.raises(ConversationFileError):
        render_pdf_page(data, 2)
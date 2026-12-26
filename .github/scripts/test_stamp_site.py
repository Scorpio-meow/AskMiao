import math
import re
import struct
import tempfile
import unittest
from pathlib import Path

import stamp_site


def box(kind, payload):
    return struct.pack(">I4s", 8 + len(payload), kind) + payload


def mvhd(version, timescale, duration):
    if version == 1:
        return box(b"mvhd", bytes([1, 0, 0, 0]) + struct.pack(">QQIQ", 0, 0, timescale, duration) + bytes(80))
    return box(b"mvhd", bytes(4) + struct.pack(">IIII", 0, 0, timescale, duration) + bytes(80))


class FilmSecondsTest(unittest.TestCase):
    def seconds(self, data):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "film.mp4"
            path.write_bytes(data)
            return stamp_site.film_seconds(path)

    def test_reads_version_0_header(self):
        self.assertEqual(self.seconds(box(b"ftyp", b"isom") + box(b"moov", mvhd(0, 1000, 88200))), 88.2)

    def test_reads_version_1_header_after_media_data(self):
        self.assertEqual(self.seconds(box(b"mdat", bytes(10)) + box(b"moov", mvhd(1, 600, 600 * 3725))), 3725)

    def test_reads_64_bit_box_size(self):
        child = mvhd(0, 1000, 88200)
        self.assertEqual(self.seconds(struct.pack(">I4sQ", 1, b"moov", 16 + len(child)) + child), 88.2)

    def test_fails_without_movie_header(self):
        with self.assertRaises(SystemExit):
            self.seconds(box(b"ftyp", b"isom") + box(b"mdat", bytes(10)))

    def test_formats_iso_duration(self):
        self.assertEqual([stamp_site.iso_duration(total) for total in (59, 88, 3600)], ["PT0M59S", "PT1M28S", "PT60M0S"])


class TranscriptTest(unittest.TestCase):
    def test_extracts_single_transcript(self):
        html = '<p>x</p><details class="film__transcript" id="t">\n  <summary>稿</summary>\n  <p>一</p>\n</details><details>y</details>'
        self.assertEqual(stamp_site.transcript(html, "頁"), "<summary>稿</summary><p>一</p>")

    def test_fails_unless_exactly_one_complete_transcript(self):
        for html in ("", '<details class="film__transcript"></details>' * 2, '<details class="film__transcript"><p>一</p>'):
            with self.subTest(html=html), self.assertRaises(SystemExit):
                stamp_site.transcript(html, "頁")



class ReleaseTrackTest(unittest.TestCase):
    def test_labels_and_raises_each_major_version_and_year_once(self):
        versions = ["11.0.0", "11.1.0", "12.0.0", "2026.12.0", "2026.12.1", "2027.1.0"]
        _, stars, _ = stamp_site.release_track([{"version": version, "date": "2026-12-23", "note": "x", "items": 1} for version in versions])
        self.assertEqual(re.findall(r'<span class="star__major" aria-hidden="true">([^<]+)</span>', stars), ["11.0", "12.0", "2026", "2027"])
        self.assertEqual(stars.count("star--year"), 2)
        heights = [float(y) - math.sin(index * 1.7) * 5 for index, y in enumerate(re.findall(r"--y: ([0-9.]+)%", stars))]
        for height, level in zip(heights, [0, 0, 1, 2, 2, 3]):
            self.assertAlmostEqual(height, 82 - level * 20, delta=0.01)

    def test_takes_notes_from_item_titles_across_categories(self):
        changelog = (
            "## [Unreleased]\n\n"
            "## [2.0.0] - 2026-12-02\n\n> [!IMPORTANT]\n> 先備份。\n\n### Added\n\n- **甲**：說明 **粗體**。\n- **乙**：說明。\n- **丙**：說明。\n\n### Fixed\n\n- **丁**：說明。\n  - **子項**：說明。\n\n"
            "## [1.0.0] - 2026-12-01\n\n### 安全性 (Security)\n\n- **戊**：說明。\n- 沒有標題的項目。\n"
        )
        self.assertEqual(stamp_site.releases(changelog), [
            {"version": "1.0.0", "date": "2026-12-01", "note": "安全性：戊。", "items": 2},
            {"version": "2.0.0", "date": "2026-12-02", "note": "新增：甲；乙。修正：丁。", "items": 4},
        ])

    def test_fails_when_a_release_has_no_item_titles(self):
        with self.assertRaises(SystemExit):
            stamp_site.releases("## [2.0.0] - 2026-12-02\n\n### Added\n\n- **甲**：說明。\n\n## [1.0.0] - 2026-12-01\n\n### Added\n\n- 沒有標題。\n")


if __name__ == "__main__":
    unittest.main()
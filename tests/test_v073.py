"""Tests for v0.7.3: accepting a suggestion in Zed ate the characters before it.

Zed removes a whole grapheme cluster per Backspace (measured 2026-10-02), so
the 6 presses sent for ``ยัะ้นื`` (python on the Thai layout, 3 clusters)
deleted 3 more characters. Normal Mac apps and Safari remove one code point
per press and must keep getting one press per code point.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

from typebench import Document, Typebench

import erase

ZED = "dev.zed.Zed"
TEXTEDIT = "com.apple.TextEdit"


@pytest.fixture
def bench():
    created = []

    def make(**kwargs):
        b = Typebench(**kwargs)
        created.append(b)
        return b

    yield make
    for b in created:
        b.close()


class TestClusterCount:
    """erase.cluster_count against what Zed did, press by press."""

    @pytest.mark.parametrize("text, clusters", [
        ("ยัะ้นื", 3),      # ยั · ะ้ · นื
        ("ดนสกำพ", 5),      # กำ is one: SARA AM joins the letter before it
        ("ที่นี่", 2),
        ("ห้อง", 3),
        ("python", 6),
        ("", 0),
    ])
    def test_measured_in_zed(self, text, clusters):
        assert erase.cluster_count(text) == clusters

    def test_a_lone_mark_is_still_one_press(self):
        assert erase.cluster_count("ั") == 1


class TestPresses:
    def test_code_points_by_default(self):
        assert erase.presses("ยัะ้นื", cluster=False) == 6

    def test_clusters_in_zed(self):
        assert erase.presses("ยัะ้นื", erase.by_cluster(ZED)) == 3

    @pytest.mark.parametrize("app", [None, "", TEXTEDIT, "com.apple.Safari"])
    def test_other_apps_keep_code_points(self, app):
        assert not erase.by_cluster(app)


class TestDocumentModel:
    """The harness's cluster mode must behave like Zed, or the tests below prove nothing."""

    def test_cluster_backspace_matches_zed(self):
        doc = Document("ABCยัะ้นื", clusters=True)
        doc.backspace(1)
        assert doc.text == "ABCยัะ้"
        doc.backspace(2)
        assert doc.text == "ABC"

    def test_code_point_backspace_matches_textedit(self):
        doc = Document("ABCยัะ้นื")
        doc.backspace(1)
        assert doc.text == "ABCยัะ้น"


class TestAcceptInZed:
    def test_python_on_the_thai_layout_keeps_the_text_before_it(self, bench):
        b = bench(text="I use ", app=ZED)
        b.type("ยัะ้นื  ")
        assert b.text == "I use python "

    def test_folder_with_sara_am(self, bench):
        b = bench(text="open ", app=ZED)
        b.type("ดนสกำพ  ")
        assert b.text == "open folder "

    def test_thai_from_english_keys_is_unchanged(self, bench):
        # Direction B erases ASCII: clusters and code points are the same.
        b = bench(text="ok ", app=ZED)
        b.type("muj  ")
        assert b.text == "ok ที่"

    def test_textedit_still_gets_one_press_per_code_point(self, bench):
        b = bench(text="I use ", app=TEXTEDIT)
        b.type("ยัะ้นื  ")
        assert b.text == "I use python "

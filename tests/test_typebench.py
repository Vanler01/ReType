"""End-to-end-ish tests: type a line, check what the document ends up holding.

These use tools/typebench.py, which drives the real callback and applies what
the daemon forwards or injects to an in-memory document. They are the only
tests that see the text a user would actually be left with.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

from typebench import Typebench  # noqa: E402


@pytest.fixture
def bench():
    """A fresh document; main's globals are restored afterwards."""
    created = []

    def make(**kwargs):
        b = Typebench(**kwargs)
        created.append(b)
        return b

    yield make
    for b in created:
        b.close()


class TestDirectionA:
    def test_thai_typed_by_mistake_becomes_english(self, bench):
        assert bench().type("ดนสกำพ  ").text == "folder "

    def test_no_leading_space_at_the_start_of_a_line(self, bench):
        assert bench().type("ดนสกำพ  ").text.startswith("folder")

    def test_text_the_daemon_never_saw_gets_no_guessed_space(self, bench):
        # Clicking into existing text and typing: the daemon has no idea what
        # is before the caret, so it adds nothing of its own.
        assert bench(text="hello").type("ดนสกำพ  ").text == "hellofolder "

    def test_after_a_typed_space_there_is_no_double_space(self, bench):
        assert bench().type("hi ดนสกำพ  ").text == "hi folder "


class TestDirectionB:
    def test_english_keys_become_thai(self, bench):
        # Thai is written without spaces between words — no trailing space
        # either (v0.7): accepting must not add one a Thai sentence typed on
        # the wrong layout would never have (Blanc, 2026-09-21).
        assert bench().type("8o  ").text == "คน"

    def test_thai_result_gets_no_leading_space_when_glued(self, bench):
        # Thai is written without spaces between words.
        assert bench(text="ฉัน").type("8o  ").text == "ฉันคน"


class TestLeavingItAlone:
    def test_intentional_english_is_untouched(self, bench):
        assert bench().type("hello ").text == "hello "

    def test_dismiss_keeps_what_was_typed(self, bench):
        b = bench().type("ดนสกำพ ")
        assert b.popup == "folder"
        b.key("\x1b")
        assert b.text == "ดนสกำพ"

    def test_a_click_cancels_the_pending_word(self, bench):
        b = bench().type("ดน")
        b.click()
        b.type("สกำพ ")
        assert b.text == "ดนสกำพ "      # nothing was replaced

    def test_password_field_is_silent(self, bench):
        assert bench(secure=True).type("ดนสกำพ  ").text == "ดนสกำพ  "

    def test_our_own_window_is_left_alone(self, bench):
        assert bench(panel_open=True).type("ดนสกำพ  ").text == "ดนสกำพ  "

    def test_numbers_are_numbers(self, bench):
        assert bench().type("2024 ").text == "2024 "


class TestPersonalDictionary:
    def test_a_word_the_user_added_is_offered(self, bench):
        # "Maccy" typed on the Thai layout — Shift+M gives "?", so the run
        # mixes ASCII and Thai (this is what v0.5 makes work end to end).
        assert bench(dictionary=["Maccy"]).type("?ฟแแั  ").text == "Maccy "

    def test_thai_loanword_from_english_keys(self, bench):
        assert bench(dictionary=["หมาล่า"]).type("s,k]jk  ").text == "หมาล่า"

    def test_the_word_itself_is_never_flagged(self, bench):
        assert bench(dictionary=["Maccy"]).type("Maccy ").text == "Maccy "


class TestMixedScript:
    """v0.5: one word, typed partly on each layout, in any position."""

    def test_switch_after_the_first_letter(self, bench):
        assert bench().type("vำพหรนื  ").text == "version "

    def test_switch_before_the_last_letters(self, bench):
        # "versio" on the Thai layout, "n" back on English
        assert bench().type("อำพหรนn  ").text == "version "

    def test_switch_in_the_middle(self, bench):
        assert bench().type("veพหion  ").text == "version "

    def test_a_real_word_boundary_is_not_a_mid_word_switch(self, bench):
        # "hello" is a word in its own right, so "helloดนสกำพ" is two words
        # glued together, not one word typed across two layouts.
        assert bench().type("helloดนสกำพ  ").text == "hello folder "

    def test_mixed_run_that_is_not_a_word_is_left_alone(self, bench):
        assert bench().type("xqzไทย  ").text == "xqzไทย  "

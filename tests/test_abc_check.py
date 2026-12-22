import shutil

import pytest

from structivize.renderers.culture.renderer_music_abc import abc_problems, abc_voices

TUNE = "X:1\nT:Scale\nM:4/4\nL:1/4\nK:C\nC D E F | G A B c |]\n"


def test_single_voice_tune_is_accepted():
    assert abc_problems(TUNE) == []
    assert abc_problems("X:1\nM:4/4\nL:1/4\nK:G\nV:1\nG A B c |]\n") == []


def test_several_voices_are_refused():
    code = "X:1\nM:4/4\nL:1/4\nK:C\nV:1 treble\nV:2 bass\nV:1\nC D E F |]\nV:2\nC, D, E, F, |]\n"
    assert abc_voices(code) == {"1", "2"}
    assert "several voices" in abc_problems(code)
    assert "several voices" in abc_problems("X:1\nM:4/4\nL:1/4\nK:C\n[V:A]C D E F |]\n[V:B]C, D, E, F, |]\n")


def test_missing_reference_number_is_refused():
    assert "no X: field" in abc_problems("T:Scale\nK:C\nC D E F |]\n")


@pytest.mark.skipif(shutil.which("abc2ly") is None, reason="abc2ly is not installed")
def test_content_the_converter_drops_is_refused():
    # a tempo change in the middle of a line: abc2ly drops the rest of the line
    code = "X:1\nM:4/4\nL:1/4\nK:C\nC D E F | Q:1/4=140 G A B c |]\n"
    assert any(problem.startswith("abc2ly") for problem in abc_problems(code))
    assert any("unknown key" in problem for problem in abc_problems("X:1\nM:4/4\nL:1/4\nK:Treble\nC D E F |]\n"))

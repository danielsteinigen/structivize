"""Codes that render without an error but to an image that does not show what the code says must be refused."""
import json

import pytest

import structivize.renderers  # noqa: F401  registers all renderers
from structivize.renderer import Renderer


def _valid(renderer: str, category: str, code: str, tmp_path) -> bool:
    instance = Renderer.registry[renderer](code=code, output_base_path=str(tmp_path / "x"), category=category)
    instance._current_tool = instance.tools[0]
    return bool(instance.verify_code())


def _table(columns: list) -> str:
    return json.dumps({"data": [{"type": "table", "header": {"values": ["Name", "Age", "City"]}, "cells": {"values": columns}}]})


def test_table_with_one_list_per_column_is_accepted(tmp_path):
    assert _valid("charts_plotly", "table", _table([["Ann", "Bob"], [31, 45], ["Rome", "Oslo"]]), tmp_path)


def test_table_with_rows_instead_of_columns_is_refused(tmp_path):
    assert not _valid("charts_plotly", "table", _table([["Ann", 31, "Rome"], ["Bob", 45, "Oslo"]]), tmp_path)


@pytest.mark.parametrize("code", ["CC(=O)O.OCC>>CC(=O)OCC.O", "[C:1][O:2]>>[C:1].[O:2]", "CCO >> CC=O"])
def test_reaction_is_accepted(code, tmp_path):
    assert _valid("chem_smarts_reaction", "mol", code, tmp_path)


@pytest.mark.parametrize("code", ["[C:1][N:2]>>[C:1] + [N:2]", "CC(=O)O + OCC>>CC(=O)OCC"])
def test_reaction_with_plus_separator_is_refused(code, tmp_path):
    assert not _valid("chem_smarts_reaction", "mol", code, tmp_path)

"""Paddle result mapping without installing or downloading OCR models."""

from __future__ import annotations

from PIL import Image
import pytest

from buycare.adapters.ocr.paddle import PaddleOcrProvider

_FIRST = [(1, 1), (9, 1), (9, 9), (1, 9)]
_ACCEPTED = [(20, 20), (30, 20), (30, 30), (20, 30)]


class NoBooleanArray:
    """An iterable with NumPy's ambiguous-truth behavior; no NumPy required."""

    def __init__(self, values):
        self.values = values

    def __iter__(self):
        return iter(self.values)

    def __getitem__(self, index):
        return self.values[index]

    def __bool__(self):
        raise ValueError("array truth value is ambiguous")


def _map(raw):
    return PaddleOcrProvider()._map_blocks(raw, "synthetic_file", 100, 80)


def test_v3_filtered_text_uses_corresponding_rec_polys():
    blocks = _map([{
        "dt_polys": [_FIRST, _ACCEPTED], "rec_polys": [_ACCEPTED],
        "rec_texts": ["synthetic accepted text"], "rec_scores": [0.99],
    }])
    assert len(blocks) == 1
    assert blocks[0].box == (20, 20, 30, 30)
    assert blocks[0].text == "synthetic accepted text"
    assert blocks[0].text_block_id == "synthetic_file-b1"
    assert blocks[0].image_width == 100 and blocks[0].image_height == 80


def test_array_fields_and_outer_results_do_not_use_boolean_truth():
    polygon = NoBooleanArray([NoBooleanArray(point) for point in _ACCEPTED])
    page = {
        "dt_polys": NoBooleanArray([_FIRST, _ACCEPTED]),
        "rec_polys": NoBooleanArray([polygon]),
        "rec_texts": NoBooleanArray(["synthetic array text"]),
        "rec_scores": NoBooleanArray([0.9]),
    }
    blocks = _map(NoBooleanArray([page]))
    assert len(blocks) == 1
    assert blocks[0].box == (20, 20, 30, 30)
    assert blocks[0].score == 0.9


@pytest.mark.parametrize("include_none", [False, True])
def test_missing_or_none_rec_polys_falls_back_to_detection_boxes(include_none):
    page = {
        "dt_polys": NoBooleanArray([_ACCEPTED]),
        "rec_texts": NoBooleanArray(["synthetic fallback"]),
        "rec_scores": NoBooleanArray([0.8]),
    }
    if include_none:
        page["rec_polys"] = None
    blocks = _map([page])
    assert len(blocks) == 1
    assert blocks[0].box == (20, 20, 30, 30)


def test_empty_rec_polys_does_not_fabricate_a_box_from_detection_fallback():
    assert _map([{
        "dt_polys": [_FIRST], "rec_polys": NoBooleanArray([]),
        "rec_texts": ["synthetic text"], "rec_scores": [0.9],
    }]) == []


@pytest.mark.parametrize("raw", [
    None, [], [None],
    [{"rec_texts": None, "rec_scores": None, "dt_polys": None}],
    [{"rec_texts": NoBooleanArray([]), "rec_scores": NoBooleanArray([]), "rec_polys": NoBooleanArray([])}],
    [{"dt_polys": [_FIRST]}],
])
def test_empty_ocr_results_map_to_no_blocks(raw):
    assert _map(raw) == []


def test_legacy_paddle_2_list_structure_is_preserved():
    blocks = _map([[[_FIRST, ("synthetic legacy text", 0.85)]]])
    assert len(blocks) == 1
    assert blocks[0].text == "synthetic legacy text"
    assert blocks[0].box == (1, 1, 9, 9)
    assert blocks[0].score == 0.85


def test_recognize_keeps_ocr_call_and_image_metadata(tmp_path, monkeypatch):
    path = tmp_path / "中文票据.png"
    Image.new("RGB", (64, 48), "white").save(path)
    calls = []

    class LocalStubEngine:
        def ocr(self, input_path):
            calls.append(input_path)
            return [{"rec_texts": ["synthetic"], "rec_scores": [0.9], "rec_polys": [_FIRST]}]

    provider = PaddleOcrProvider()
    monkeypatch.setattr(provider, "_ensure_engine", lambda: LocalStubEngine())
    result = provider.recognize(path, "synthetic_file")
    assert calls == [str(path)]
    assert result.evidence_id == "synthetic_file"
    assert result.blocks[0].image_width == 64
    assert result.blocks[0].image_height == 48


def test_cpu_constructor_fallback_is_preserved_without_models():
    calls = []
    engine = object()

    def constructor(**kwargs):
        calls.append(kwargs)
        if "use_gpu" in kwargs:
            raise ValueError("unknown legacy parameter")
        return engine

    assert PaddleOcrProvider()._build_engine(constructor) is engine
    assert calls == [
        {"use_angle_cls": True, "lang": "ch", "use_gpu": False},
        {"use_angle_cls": True, "lang": "ch", "device": "cpu"},
    ]

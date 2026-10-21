"""DeepSeek vision OCR boundaries using local synthetic images and HTTP mocks."""

from __future__ import annotations

import base64
import io
import json
import traceback

import httpx
from PIL import Image
import pytest

from buycare.adapters.ocr import deepseek_vision as vision

_SECRET = "synthetic-secret-not-a-real-api-key"
_REMOTE = "private-remote-text-and-path-C:/private/image.png"


def _provider(**kwargs):
    options = {"api_key": _SECRET, "base_url": "https://api.deepseek.com"}
    options.update(kwargs)
    return vision.DeepSeekVisionOcrProvider(**options)


def _envelope(content, finish_reason="stop"):
    return {"choices": [{"message": {"content": content}, "finish_reason": finish_reason}]}


def _response(content=None, *, status=200, envelope=None, headers=None):
    if envelope is None:
        envelope = _envelope(json.dumps({"lines": content or []}, ensure_ascii=False))
    return httpx.Response(status, headers=headers, stream=httpx.ByteStream(
        json.dumps(envelope, ensure_ascii=True).encode("utf-8")
    ))


@pytest.fixture
def image_path(tmp_path):
    folder = tmp_path / "合成凭证目录"
    folder.mkdir()
    path = folder / "中文小票.png"
    Image.new("RGB", (64, 48), "white").save(path)
    return path


@pytest.fixture
def mock_http(monkeypatch):
    original_client = httpx.Client

    def install(handler):
        calls, options = [], []

        def tracked(request):
            calls.append(request)
            return handler(request)

        def client_factory(**kwargs):
            options.append(kwargs)
            return original_client(transport=httpx.MockTransport(tracked), **kwargs)

        monkeypatch.setattr(vision.httpx, "Client", client_factory)
        return calls, options

    return install


def _assert_safe(error, *private_values):
    rendered = "".join(traceback.format_exception(error.value))
    assert _SECRET not in rendered
    assert _REMOTE not in rendered
    for value in private_values:
        assert value not in str(error.value)
    assert error.value.__suppress_context__ or error.value.__context__ is None


def test_request_uses_local_base64_and_returns_honest_full_image_blocks(image_path, mock_http, caplog):
    original = image_path.read_bytes()
    calls, options = mock_http(lambda _: _response(["商品：合成杯子", "金额：0.00"]))
    result = _provider(timeout=2.5).recognize(image_path, "receipt_a")
    assert len(calls) == 1
    request = calls[0]
    assert request.method == "POST"
    assert str(request.url) == "https://api.deepseek.com/chat/completions"
    assert request.headers["authorization"] == f"Bearer {_SECRET}"
    assert request.headers["accept-encoding"] == "identity"
    payload = json.loads(request.content)
    assert payload["model"] == "deepseek-flash"
    assert payload["max_tokens"] == 8192
    assert payload["temperature"] == 0
    assert payload["response_format"] == {"type": "json_object"}
    assert payload["thinking"] == {"type": "disabled"}
    assert payload["messages"][0]["role"] == "system"
    guidance = payload["messages"][0]["content"]
    assert "商品标题" in guidance and "已选规格/数量" in guidance
    assert "售后条款不要混为一行" in guidance
    assert "没有标签不能自行添加标签" in guidance
    user = payload["messages"][1]
    assert user["role"] == "user"
    image = [part for part in user["content"] if part["type"] == "image_url"]
    assert len(image) == 1
    assert image[0]["image_url"]["detail"] == "original"
    prefix, encoded = image[0]["image_url"]["url"].split(",", 1)
    assert prefix == "data:image/png;base64"
    assert base64.b64decode(encoded) == original
    assert len(request.content) < 48 * 1024 * 1024
    assert _SECRET.encode() not in request.content
    assert image_path.name.encode() not in request.content
    assert str(image_path).encode() not in request.content
    assert "receipt_a" not in request.content.decode()
    assert options == [{"timeout": 2.5, "follow_redirects": False, "trust_env": False}]
    assert image_path.read_bytes() == original
    assert result.evidence_id == "receipt_a"
    assert [block.text_block_id for block in result.blocks] == ["receipt_a-b1", "receipt_a-b2"]
    for block in result.blocks:
        assert block.evidence_id == "receipt_a"
        assert block.box == (0, 0, 64, 48)
        assert block.score == 0
        assert (block.image_width, block.image_height) == (64, 48)
        assert block.coord_version == "deepseek-vision-full-image-v1"
    assert _SECRET not in caplog.text
    assert "商品：合成杯子" not in caplog.text
    assert str(image_path) not in caplog.text


@pytest.mark.parametrize("model", ["deepseek-flash", "deepseek-v4-flash-vision-exp"])
def test_only_documented_vision_models_are_accepted(model, image_path, mock_http):
    calls, _ = mock_http(lambda _: _response([]))
    assert _provider(model=model).recognize(image_path, "a").blocks == []
    assert json.loads(calls[0].content)["model"] == model


@pytest.mark.parametrize("model", ["deepseek-chat", "deepseek-reasoner", "unknown-vision", "", None])
def test_text_or_unknown_models_are_rejected_safely(model):
    with pytest.raises(RuntimeError) as error:
        _provider(model=model)
    _assert_safe(error)


@pytest.mark.parametrize("key", [None, "", "has space", "leading\nnewline", "carriage\rreturn", "tab\tkey", "control\x00key", "unicode密钥"])
def test_invalid_api_keys_never_enter_headers_or_exception_text(key):
    with pytest.raises(RuntimeError) as error:
        _provider(api_key=key)
    _assert_safe(error)
    if key:
        assert key not in str(error.value)


@pytest.mark.parametrize("url", ["ftp://example.test", "https://user:secret@example.test", "https://example.test?key=secret", "https://example.test#secret", "https://", "https://example.test:invalid", "https://example.test\r\nSecret: value"])
def test_invalid_endpoint_configuration_is_safe(url):
    with pytest.raises(RuntimeError) as error:
        _provider(base_url=url)
    _assert_safe(error, url)


@pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf"), True, "not-a-number"])
def test_invalid_timeouts_are_rejected(timeout):
    with pytest.raises(RuntimeError):
        _provider(timeout=timeout)


@pytest.mark.parametrize("limits", [
    {"max_image_bytes": 0}, {"max_image_bytes": 32 * 1024 * 1024 + 1},
    {"max_image_bytes": True}, {"max_image_pixels": 0}, {"max_image_pixels": True},
])
def test_invalid_image_limits_are_rejected(limits):
    with pytest.raises(RuntimeError):
        _provider(**limits)


def test_base_path_and_default_timeout_are_preserved(image_path, mock_http):
    calls, options = mock_http(lambda _: _response([]))
    _provider(base_url="https://api.deepseek.com/v1/").recognize(image_path, "a")
    assert str(calls[0].url) == "https://api.deepseek.com/v1/chat/completions"
    assert options[0]["timeout"] == 30


@pytest.mark.parametrize("format_name,mime", [("JPEG", "image/jpeg"), ("PNG", "image/png"), ("WEBP", "image/webp")])
def test_image_content_not_filename_determines_type(tmp_path, mock_http, format_name, mime):
    path = tmp_path / "故意错误扩展名.txt"
    Image.new("RGB", (8, 6), "white").save(path, format=format_name)
    calls, _ = mock_http(lambda _: _response(["合成文字"]))
    result = _provider().recognize(path, "a")
    assert (result.blocks[0].image_width, result.blocks[0].image_height) == (8, 6)
    assert f"data:{mime};base64," in calls[0].content.decode()


@pytest.mark.parametrize("format_name", ["BMP", "TIFF", "GIF"])
def test_other_formats_fail_before_network(tmp_path, mock_http, format_name):
    path = tmp_path / "unsupported.png"
    Image.new("RGB", (8, 6)).save(path, format=format_name)
    calls, _ = mock_http(lambda _: _response([]))
    with pytest.raises(RuntimeError):
        _provider().recognize(path, "a")
    assert calls == []


@pytest.mark.parametrize("data", [b"", b"not a png", b"\x89PNG\r\n\x1a\ntruncated"])
def test_empty_or_corrupt_images_fail_without_network(tmp_path, mock_http, data):
    path = tmp_path / "invalid.png"
    path.write_bytes(data)
    calls, _ = mock_http(lambda _: _response([]))
    with pytest.raises(RuntimeError) as error:
        _provider().recognize(path, "a")
    _assert_safe(error, str(path))
    assert calls == []


def test_missing_image_error_does_not_reveal_chinese_absolute_path(tmp_path, mock_http):
    path = tmp_path / "私密目录" / "用户票据.png"
    calls, _ = mock_http(lambda _: _response([]))
    with pytest.raises(RuntimeError) as error:
        _provider().recognize(path, "a")
    _assert_safe(error, str(path))
    assert calls == []


def test_upload_byte_limit_reads_only_maximum_plus_one_and_closes_file(mock_http):
    reads = []

    class TrackedFile(io.BytesIO):
        def read(self, count=-1):
            reads.append(count)
            return super().read(count)

    source = TrackedFile(b"x" * 100)

    class LocalPath:
        def open(self, mode):
            assert mode == "rb"
            return source

    calls, _ = mock_http(lambda _: _response([]))
    with pytest.raises(RuntimeError):
        _provider(max_image_bytes=20).recognize(LocalPath(), "a")
    assert reads == [21]
    assert source.closed
    assert calls == []


def test_exact_image_byte_limit_is_allowed(image_path, mock_http):
    calls, _ = mock_http(lambda _: _response([]))
    assert _provider(max_image_bytes=image_path.stat().st_size).recognize(image_path, "a").blocks == []
    assert len(calls) == 1


@pytest.mark.parametrize("size", [(8193, 1), (1, 8193)])
def test_single_side_limit_prevents_network(tmp_path, mock_http, size):
    path = tmp_path / "long.png"
    Image.new("RGB", size).save(path)
    calls, _ = mock_http(lambda _: _response([]))
    with pytest.raises(RuntimeError):
        _provider().recognize(path, "a")
    assert calls == []


def test_pixel_limit_is_checked_before_network(image_path, mock_http):
    calls, _ = mock_http(lambda _: _response([]))
    with pytest.raises(RuntimeError):
        _provider(max_image_pixels=64 * 48 - 1).recognize(image_path, "a")
    assert calls == []
    assert _provider(max_image_pixels=64 * 48).recognize(image_path, "a").blocks == []
    assert len(calls) == 1


@pytest.mark.parametrize("status", [401, 403, 429, 500, 503, 302, 307])
def test_http_errors_and_redirects_are_safe_and_not_retried(image_path, mock_http, status, caplog):
    calls, _ = mock_http(lambda _: _response(
        status=status, envelope={"error": _REMOTE + _SECRET},
        headers={"Location": "https://untrusted.example/secret"},
    ))
    with pytest.raises(RuntimeError) as error:
        _provider().recognize(image_path, "a")
    _assert_safe(error, str(image_path))
    assert len(calls) == 1
    assert calls[0].url.host == "api.deepseek.com"
    assert _SECRET not in caplog.text and _REMOTE not in caplog.text


@pytest.mark.parametrize("failure_type", [httpx.ReadTimeout, httpx.ConnectTimeout, httpx.ConnectError, httpx.ReadError])
def test_network_failures_hide_original_details_and_make_one_request(image_path, mock_http, failure_type):
    def handler(request):
        raise failure_type(_REMOTE + _SECRET, request=request)

    calls, _ = mock_http(handler)
    with pytest.raises(RuntimeError) as error:
        _provider().recognize(image_path, "a")
    _assert_safe(error, str(image_path))
    assert len(calls) == 1


@pytest.mark.parametrize("envelope", [
    {}, {"choices": []}, {"choices": None}, {"choices": [None]},
    {"choices": [{"message": None, "finish_reason": "stop"}]},
    _envelope(None), _envelope(""), _envelope(" \ufeff\t"), _envelope([]),
    _envelope('{"lines": []}', "length"), _envelope('{"lines": []}', "content_filter"),
    _envelope('{"lines": []}', "tool_calls"), _envelope('{"lines": []}', None),
    {"choices": [{"message": {"content": '{"lines": []}'}}]},
    {"choices": [{"message": {"content": '{"lines": []}'}, "finish_reason": "stop"}] * 2},
])
def test_empty_malformed_or_unfinished_completion_is_not_success(image_path, mock_http, envelope):
    mock_http(lambda _: _response(envelope=envelope))
    with pytest.raises(RuntimeError) as error:
        _provider().recognize(image_path, "a")
    _assert_safe(error)


@pytest.mark.parametrize("content", [
    "not json " + _REMOTE, '```json\n{"lines": []}\n```', '[]', '{}',
    '{"lines":null}', '{"lines":true}', '{"lines":"text"}', '{"lines":[1]}',
    '{"lines":[],"extra":"' + _REMOTE + '"}', '{"lines": [], "lines": ["duplicate"]}',
    '{"lines":[NaN]}', '{"lines":["\\ud800"]}', '{"lines":["first\\nsecond"]}',
    '{"lines":["first\\u0000second"]}',
])
def test_non_strict_transcription_is_rejected_without_remote_echo(image_path, mock_http, content):
    mock_http(lambda _: _response(envelope=_envelope(content)))
    with pytest.raises(RuntimeError) as error:
        _provider().recognize(image_path, "a")
    _assert_safe(error)


def test_invalid_outer_json_is_safe(image_path, mock_http):
    mock_http(lambda _: httpx.Response(200, stream=httpx.ByteStream((_REMOTE + _SECRET).encode())))
    with pytest.raises(RuntimeError) as error:
        _provider().recognize(image_path, "a")
    _assert_safe(error)


@pytest.mark.parametrize("lines", [["x"] * 2001, ["x" * 4001], ["😀" * 2001], ["x" * 4000] * 26, [" " * 4001]])
def test_line_count_utf16_length_and_total_text_limits(image_path, mock_http, lines):
    mock_http(lambda _: _response(lines))
    with pytest.raises(RuntimeError):
        _provider().recognize(image_path, "a")


@pytest.mark.parametrize("lines", [["😀" * 2000], ["x"] * 2000, ["x" * 4000] * 25])
def test_exact_text_limits_are_accepted(image_path, mock_http, lines):
    mock_http(lambda _: _response(lines))
    assert [block.text for block in _provider().recognize(image_path, "a").blocks] == lines


def test_empty_lines_and_bom_only_lines_are_empty_ocr(image_path, mock_http):
    mock_http(lambda _: _response(["", " \ufeff\t\ufeff\n "]))
    assert _provider().recognize(image_path, "a").blocks == []


def test_mixed_bom_edges_trim_but_internal_bom_and_spaces_are_preserved(image_path, mock_http):
    mock_http(lambda _: _response([" \ufeff\t\ufeff商品  名称\ufeff \n\ufeff", "内\ufeff部"] ))
    blocks = _provider().recognize(image_path, "a").blocks
    assert [block.text for block in blocks] == ["商品  名称", "内\ufeff部"]


def test_two_images_keep_separate_source_ids(image_path, mock_http):
    calls, _ = mock_http(lambda _: _response(["同样的合成文字"]))
    provider = _provider()
    first = provider.recognize(image_path, "receipt_a")
    second = provider.recognize(image_path, "receipt_b")
    assert len(calls) == 2
    assert first.blocks[0].text_block_id == "receipt_a-b1"
    assert second.blocks[0].text_block_id == "receipt_b-b1"
    assert first.blocks[0].evidence_id != second.blocks[0].evidence_id


class CountingStream(httpx.SyncByteStream):
    def __init__(self, chunks):
        self.chunks = chunks
        self.yielded = 0
        self.closed = False

    def __iter__(self):
        for chunk in self.chunks:
            self.yielded += len(chunk)
            yield chunk

    def close(self):
        self.closed = True


def test_streaming_response_is_bounded_without_content_length(image_path, mock_http):
    stream = CountingStream([b"x" * 65536] * 40)
    calls, _ = mock_http(lambda _: httpx.Response(200, stream=stream))
    with pytest.raises(RuntimeError) as error:
        _provider().recognize(image_path, "a")
    _assert_safe(error)
    assert stream.yielded == 1024 * 1024 + 65536
    assert stream.closed
    assert len(calls) == 1


def test_oversized_content_length_rejects_before_reading(image_path, mock_http):
    stream = CountingStream([b"unused"])
    mock_http(lambda _: httpx.Response(200, headers={"Content-Length": str(1024 * 1024 + 1)}, stream=stream))
    with pytest.raises(RuntimeError):
        _provider().recognize(image_path, "a")
    assert stream.yielded == 0
    assert stream.closed


def test_compressed_response_is_rejected_without_decompression(image_path, mock_http):
    stream = CountingStream([b"unused compressed contents"])
    mock_http(lambda _: httpx.Response(200, headers={"Content-Encoding": "gzip"}, stream=stream))
    with pytest.raises(RuntimeError):
        _provider().recognize(image_path, "a")
    assert stream.yielded == 0
    assert stream.closed


class ManualClock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class TimedStream(httpx.SyncByteStream):
    def __init__(self, clock, chunks, *, seconds_per_chunk):
        self.clock = clock
        self.chunks = chunks
        self.seconds_per_chunk = seconds_per_chunk
        self.reads = 0
        self.closed = False

    def __iter__(self):
        for chunk in self.chunks:
            self.clock.now += self.seconds_per_chunk
            self.reads += 1
            yield chunk

    def close(self):
        self.closed = True


def test_continuous_blank_keepalive_stops_at_deadline_without_retry(image_path, mock_http, monkeypatch):
    clock = ManualClock()
    monkeypatch.setattr(vision, "monotonic", clock)
    stream = TimedStream(clock, [b"\n"] * 1000, seconds_per_chunk=0.4)
    calls, _ = mock_http(lambda _: httpx.Response(200, stream=stream))
    with pytest.raises(RuntimeError, match="超时") as error:
        _provider(timeout=1).recognize(image_path, "a")
    _assert_safe(error)
    # Raw one-byte keepalives must be examined as they arrive, without waiting
    # for a 64 KiB aggregate that could otherwise take hours to fill.
    assert stream.reads == 3
    assert stream.closed
    assert len(calls) == 1


def test_slow_complete_json_chunk_arriving_after_deadline_is_rejected(image_path, mock_http, monkeypatch):
    clock = ManualClock()
    monkeypatch.setattr(vision, "monotonic", clock)
    envelope = _envelope(json.dumps({"lines": ["late synthetic text"]}))
    stream = TimedStream(clock, [json.dumps(envelope).encode()], seconds_per_chunk=1.1)
    calls, _ = mock_http(lambda _: httpx.Response(200, stream=stream))
    with pytest.raises(RuntimeError, match="超时") as error:
        _provider(timeout=1).recognize(image_path, "a")
    _assert_safe(error)
    assert stream.reads == 1
    assert stream.closed
    assert len(calls) == 1


def test_normal_blank_keepalives_then_json_within_deadline_succeed(image_path, mock_http, monkeypatch):
    clock = ManualClock()
    monkeypatch.setattr(vision, "monotonic", clock)
    envelope = _envelope(json.dumps({"lines": ["synthetic text"]}))
    stream = TimedStream(clock, [b"\n", b" \r\n", json.dumps(envelope).encode()], seconds_per_chunk=0.1)

    def handler(request):
        clock.now += 0.2  # Header acquisition also consumes the total budget.
        return httpx.Response(200, stream=stream)

    calls, _ = mock_http(handler)
    result = _provider(timeout=1).recognize(image_path, "a")
    assert [block.text for block in result.blocks] == ["synthetic text"]
    # This is the initial body-read budget, not an ineffective per-chunk update.
    assert calls[0].extensions["timeout"]["read"] == pytest.approx(0.8)
    assert calls[0].extensions["timeout"]["connect"] == 1
    assert calls[0].extensions["timeout"]["write"] == 1
    assert stream.reads == 3
    assert stream.closed
    assert len(calls) == 1


@pytest.mark.parametrize("category,product", [
    ("数码", "合成智能手表X1"), ("家电", "合成冰箱X1"),
    ("家居", "合成台灯X1"), ("其他", "合成跑鞋X1"), ("未分类", "未辨认商品"),
])
def test_category_metadata_is_separate_from_transcribed_lines(image_path, mock_http, category, product):
    lines = ["商品名称：" + product, "实付金额：23.40"]
    content = json.dumps({"lines": lines, "category": {"value": category, "quote": product}}, ensure_ascii=False)
    calls, _ = mock_http(lambda _: _response(envelope=_envelope(content)))
    result = _provider().recognize(image_path, "file-category")
    assert [block.text for block in result.blocks] == lines
    prompt = json.loads(calls[0].content)["messages"][0]["content"]
    assert "推断的可编辑候选，不是图片原文事实" in prompt
    assert "禁止为说明分类而新增、改写或伪造任何 OCR 行" in prompt
    assert "不能只引用金额、日期或店名" in prompt
    assert "不能用其他代替未知" in prompt and "应忽略" in prompt
    if category == "未分类":
        assert result.category_hint is None
    else:
        hint = result.category_hint
        assert hint.value == category and hint.quote == product
        assert hint.source_evidence_id == "file-category"
        assert hint.source_block_id == result.blocks[0].text_block_id
        assert hint.quote in result.blocks[0].text


@pytest.mark.parametrize("category", [
    None, [], "数码", {}, {"value": "数码"},
    {"value": "食品", "quote": "合成手机"},
    {"value": None, "quote": "合成手机"},
    {"value": "数码", "quote": " \ufeff "},
    {"value": "数码", "quote": "不是原文的商品"},
    {"value": "数码", "quote": 123},
    {"value": "数码", "quote": "合成手机", "source_evidence_id": "forged"},
    {"value": "数码", "quote": "合成手机" * 150},
])
def test_bad_optional_category_does_not_discard_valid_ocr(image_path, mock_http, category):
    lines = ["商品名称：合成手机", "实付金额：0.00"]
    content = json.dumps({"lines": lines, "category": category}, ensure_ascii=True)
    calls, _ = mock_http(lambda _: _response(envelope=_envelope(content)))
    result = _provider().recognize(image_path, "file-category")
    assert result.category_hint is None
    assert [block.text for block in result.blocks] == lines
    assert len(calls) == 1


def test_category_quote_matches_retained_block_after_blank_lines_are_removed(image_path, mock_http):
    content = json.dumps({"lines": [" \ufeff ", "商品名称：合成手机"],
                          "category": {"value": "数码", "quote": "\ufeff 合成手机 \ufeff"}})
    mock_http(lambda _: _response(envelope=_envelope(content)))
    result = _provider().recognize(image_path, "file-category")
    assert len(result.blocks) == 1
    assert result.category_hint.source_block_id == "file-category-b1"
    assert result.category_hint.quote == "合成手机"

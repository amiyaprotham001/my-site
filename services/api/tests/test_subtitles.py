import pytest

from app.subtitles import convert_subtitle, detect_subtitle_extension


def test_detect_subtitles_from_content_and_extension():
    assert detect_subtitle_extension(
        "captions.srt",
        b"1\n00:00:01,000 --> 00:00:02,000\nHello\n",
    ) == "srt"
    assert detect_subtitle_extension(
        "../../captions.vtt",
        b"\xef\xbb\xbfWEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHello\n",
    ) == "vtt"
    assert detect_subtitle_extension("captions.mp4", b"WEBVTT\n") is None
    assert detect_subtitle_extension("captions.srt", b"<html>not a subtitle</html>") is None


def test_convert_srt_to_vtt_and_vtt_to_srt():
    srt = b"1\r\n00:00:01,000 --> 00:00:02,000\r\nHello\r\n"
    vtt = convert_subtitle(srt, "srt", "vtt")
    assert vtt == b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHello\n"

    converted = convert_subtitle(
        b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHello\n",
        "vtt",
        "srt",
    )
    assert converted == b"1\n00:00:01,000 --> 00:00:02,000\nHello\n"

    short_vtt = convert_subtitle(
        b"WEBVTT\n\n00:01.000 --> 00:02.000\nShort timestamp\n",
        "vtt",
        "srt",
    )
    assert short_vtt == b"1\n00:01,000 --> 00:02,000\nShort timestamp\n"


@pytest.mark.parametrize(
    ("data", "source_format", "output_format", "error"),
    [
        (b"", "srt", "vtt", "empty_subtitle"),
        (b"\xff", "srt", "vtt", "invalid_subtitle_encoding"),
        (b"not captions", "srt", "vtt", "invalid_subtitle"),
        (b"00:00:00.000 --> 00:00:01.000\nmissing header", "vtt", "srt", "invalid_subtitle"),
    ],
)
def test_reject_invalid_subtitles(data, source_format, output_format, error):
    with pytest.raises(ValueError, match=error):
        convert_subtitle(data, source_format, output_format)

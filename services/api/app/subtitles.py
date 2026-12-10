import re
from pathlib import Path


_TIMING = re.compile(
    r"^\s*(?:\d{2,}:)?\d{2}:\d{2}[,.]\d{1,3}\s+-->\s+"
    r"(?:\d{2,}:)?\d{2}:\d{2}[,.]\d{1,3}(?:\s+.*)?$"
)


def detect_subtitle_extension(filename: str | None, prefix: bytes) -> str | None:
    if not filename:
        return None
    extension = Path(filename.replace("\\", "/")).suffix.lower()
    if extension not in {".srt", ".vtt"}:
        return None
    try:
        text = prefix.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    if extension == ".vtt" and text.lstrip().startswith("WEBVTT"):
        return "vtt"
    if extension == ".srt" and any(_TIMING.fullmatch(line) for line in text.splitlines()):
        return "srt"
    return None


def convert_subtitle(data: bytes, source_format: str, output_format: str) -> bytes:
    if source_format not in {"srt", "vtt"} or output_format not in {"srt", "vtt"}:
        raise ValueError("unsupported_subtitle_format")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("invalid_subtitle_encoding") from exc

    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise ValueError("empty_subtitle")

    if source_format == "srt":
        blocks = [block for block in re.split(r"\n{2,}", text) if block.strip()]
        cues = []
        for block in blocks:
            lines = block.splitlines()
            timing_index = next(
                (index for index, line in enumerate(lines) if "-->" in line),
                None,
            )
            if timing_index is None or not _TIMING.fullmatch(lines[timing_index]):
                raise ValueError("invalid_subtitle")
            if not any(line.strip() for line in lines[timing_index + 1 :]):
                raise ValueError("invalid_subtitle")
            timing = lines[timing_index].replace(",", ".")
            cues.append("\n".join([timing, *lines[timing_index + 1 :]]))
        if not cues:
            raise ValueError("empty_subtitle")
        result = "\n\n".join(cues)
        if output_format == "vtt":
            result = f"WEBVTT\n\n{result}"
        else:
            numbered = []
            for index, cue in enumerate(cues, start=1):
                timing, *contents = cue.splitlines()
                numbered.append(f"{index}\n{timing.replace('.', ',')}\n" + "\n".join(contents))
            result = "\n\n".join(numbered)
        return f"{result}\n".encode("utf-8")

    blocks = [block for block in re.split(r"\n{2,}", text) if block.strip()]
    if not blocks[0].lstrip("\ufeff").startswith("WEBVTT"):
        raise ValueError("invalid_subtitle")
    cues = []
    for block in blocks[1:]:
        if block.startswith(("NOTE", "STYLE", "REGION")):
            continue
        lines = block.splitlines()
        timing_index = next(
            (index for index, line in enumerate(lines) if "-->" in line),
            None,
        )
        if timing_index is None or not _TIMING.fullmatch(lines[timing_index]):
            raise ValueError("invalid_subtitle")
        contents = lines[timing_index + 1 :]
        if not any(line.strip() for line in contents):
            raise ValueError("invalid_subtitle")
        timing = lines[timing_index].replace(".", ",")
        cues.append("\n".join([timing, *contents]))
    if not cues:
        raise ValueError("empty_subtitle")

    numbered = []
    for index, cue in enumerate(cues, start=1):
        timing, *contents = cue.splitlines()
        numbered.append(f"{index}\n{timing}\n" + "\n".join(contents))
    joined_cues = "\n\n".join(cues)
    result = "\n\n".join(numbered) if output_format == "srt" else f"WEBVTT\n\n{joined_cues}"
    return f"{result}\n".encode("utf-8")

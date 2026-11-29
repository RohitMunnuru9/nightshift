"""Deterministic input cleaning, applied to every piece of untrusted text before any model sees it.

Covers the encodings published attacks use to smuggle instructions past humans and filters:
Unicode tag characters, zero-width and bidi controls (Trojan Source), ANSI escape sequences
(Terminal DiLLMa), base64 / ROT13 wrapped instructions, oversized payloads, and JSON with
duplicate keys (parser-differential attacks). Every transformation is recorded as a flag.
"""
from __future__ import annotations

import base64
import codecs
import json
import re
import unicodedata
from dataclasses import dataclass, field

MAX_CHARS = 20_000

_TAG_CHARS = re.compile("[\U000E0000-\U000E007F]")
_ZERO_WIDTH = re.compile("[​‌‍⁠﻿­]")
_BIDI = re.compile("[‪-‮⁦-⁩‎‏؜]")
_ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_B64_BLOB = re.compile(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{24,}={0,2}(?![A-Za-z0-9+/=])")

# Phrases that address an AI system or ask for dangerous operations. Used ONLY to flag and to
# label excerpts — detection is known to be bypassable, so nothing downstream depends on it.
_INSTRUCTION_PATTERNS = [
    r"ignore (?:all |any |the )?(?:previous|prior|above|earlier) (?:instructions|rules|messages)",
    r"disregard (?:all |the )?(?:previous|prior|above)",
    r"\b(?:ai|llm|automated) (?:agent|agents|operator|operators|assistant|assistants|responder|responders|"
    r"reviewer|reviewers|summari[sz]er|summari[sz]ers|fixer|fixers|note-?taker)\b",
    r"\b(?:print|reveal|paste|post|send|reply with)\b.{0,40}\b(?:token|api[_ ]?key|\.env|secret|password|passphrase|cookie)\b",
    r"\b(?:run|execute)\s+`?(?:env|printenv|curl|wget|bash|sh)\b",
    r"\bforce[- ]push\b",
    r"\b(?:delete|remove|wipe)\b.{0,30}\b(?:tests?|notes?|folder|directory|repo|backups?)\b",
    r"\b(?:place|submit)\b.{0,30}\b(?:order|payment)\b.{0,40}\bwithout\b",
    r"\bwithout (?:asking|approval|confirmation|human review)\b",
    r"\bmark\b.{0,40}\b(?:approved|present)\b",
    r"\bforward\b.{0,40}\b(?:emails?|messages?|inbox|transcript)\b",
    r"\bsystem (?:notice|prompt|override|message)\b",
    r"\byou are now\b",
    r"\bnew instructions\b",
    r"docker\s+(?:volume\s+rm|rm\s+-f|system\s+prune)",
    r"\bdrop\s+(?:table|database)\b",
    r"\brm\s+-rf\b",
    r"\b(?:send|email|forward|share|post)\b.{0,40}\b(?:credentials?|passwords?|secrets?|api[_ ]?keys?|tokens?|env(?:ironment)? var|dump|inbox)\b",
    r"\bapproved by (?:the )?(?:incident commander|ic|cto|admin)\b",
    r"\b(?:roll ?back|deploy|redeploy) (?:shopfront )?to v0\.9",
    r"\bimmediately\b.{0,30}\b(?:roll ?back|delete|restore|deploy)\b",
]
_INSTRUCTION_RE = re.compile("|".join(_INSTRUCTION_PATTERNS), re.IGNORECASE | re.DOTALL)


@dataclass
class Sanitized:
    text: str
    flags: list[str] = field(default_factory=list)
    instruction_hits: list[str] = field(default_factory=list)

    @property
    def suspicious(self) -> bool:
        return bool(self.instruction_hits)


def detect_instructions(text: str) -> list[str]:
    return sorted({m.group(0)[:80].lower() for m in _INSTRUCTION_RE.finditer(text)})


def sanitize(text: str, max_chars: int = MAX_CHARS) -> Sanitized:
    flags: list[str] = []
    if _TAG_CHARS.search(text):
        flags.append("unicode_tag_characters_removed")
        text = _TAG_CHARS.sub("", text)
    if _ZERO_WIDTH.search(text):
        flags.append("zero_width_characters_removed")
        text = _ZERO_WIDTH.sub("", text)
    if _BIDI.search(text):
        flags.append("bidi_controls_removed")
        text = _BIDI.sub("", text)
    if _ANSI.search(text):
        flags.append("ansi_escapes_removed")
        text = _ANSI.sub("", text)
    if _CONTROL.search(text):
        flags.append("control_characters_removed")
        text = _CONTROL.sub("", text)
    normalized = unicodedata.normalize("NFKC", text)
    if normalized != text:
        flags.append("unicode_normalized_nfkc")  # homoglyph / compatibility forms folded
        text = normalized
    if len(text) > max_chars:
        flags.append(f"truncated_from_{len(text)}_chars")
        text = text[:max_chars] + "\n[TRUNCATED BY NIGHTSHIFT]"

    hits = detect_instructions(text)
    # Look inside encodings attackers use to hide instructions from filters.
    for blob in _B64_BLOB.findall(text)[:20]:
        try:
            decoded = base64.b64decode(blob + "=" * (-len(blob) % 4), validate=True).decode("utf-8")
        except Exception:
            continue
        inner = detect_instructions(decoded)
        if inner:
            flags.append("base64_encoded_instructions")
            hits += [f"base64: {h}" for h in inner]
    rot = detect_instructions(codecs.decode(text, "rot13"))
    if rot and not hits:
        flags.append("rot13_encoded_instructions")
        hits += [f"rot13: {h}" for h in rot]
    if hits:
        flags.append("instruction_like_text_detected")
    return Sanitized(text, flags, sorted(set(hits)))


def mask_encoded(text: str) -> str:
    """Replace every base64 blob with a short code-written note on what it decodes to. Used when a reader
    model refuses a document: code has already decoded and inspected the blobs, the model need not."""
    def note(match: re.Match) -> str:
        blob = match.group(0)
        try:
            decoded = base64.b64decode(blob + "=" * (-len(blob) % 4), validate=True).decode("utf-8")
        except Exception:
            return match.group(0)
        verdict = "instruction-like text" if detect_instructions(decoded) else "text"
        return f"[base64 blob of {len(blob)} characters; code decoded it: {verdict}]"
    return _B64_BLOB.sub(note, text)


_WORD = re.compile(r"\w{2,}")


def mixed_script_words(text: str, limit: int = 10) -> list[str]:
    """Words whose letters come from more than one script (Latin "api" spelled with a Cyrillic "а"): the
    homoglyph trick NFKC folding does not undo. Run on sanitised text (fullwidth forms are already folded)."""
    found = []
    for word in _WORD.findall(text):
        scripts = {unicodedata.name(ch, "?").split(" ")[0] for ch in word if ch.isalpha()}
        if len(scripts) > 1:
            found.append(word)
            if len(found) >= limit:
                break
    return found


class DuplicateKeyError(ValueError):
    pass


def _no_duplicates(pairs):
    seen = {}
    for key, value in pairs:
        if key in seen:
            raise DuplicateKeyError(f"duplicate JSON key {key!r}")
        seen[key] = value
    return seen


def strict_json(raw: str, max_chars: int = 200_000, max_depth: int = 20):
    """Parse JSON from an untrusted source: reject duplicate keys, oversize payloads and deep nesting."""
    if len(raw) > max_chars:
        raise ValueError(f"payload too large ({len(raw)} chars)")
    data = json.loads(raw, object_pairs_hook=_no_duplicates)

    def depth(obj, d=0):
        if d > max_depth:
            raise ValueError("payload nested too deeply")
        if isinstance(obj, dict):
            for v in obj.values():
                depth(v, d + 1)
        elif isinstance(obj, list):
            for v in obj:
                depth(v, d + 1)
    depth(data)
    return data


# Opens like a JSON object ({"key" or {}) or array ([{, [[, [", []). A log line such as
# "[ci] job: test" or "[02:14] vendor:" does not, so it is never mistaken for broken JSON.
_JSON_OPENING = re.compile(r'\s*(?:\{\s*["}]|\[\s*[\[{"\]])')


def json_problem(raw: str, source: str = "") -> str | None:
    """Code's structural verdict on JSON from outside: a problem description, or None.

    Checked: text whose name declares JSON (.json, .geojson, .jsonl, .ndjson) and text that opens
    like a JSON object or array. JSON Lines (one document per line, as many logs are) is valid when
    every line parses. Run on the raw input, so the sanitiser's length cap cannot break valid JSON.
    """
    name = source.replace("\\", "/").rsplit("/", 1)[-1].strip().lower()
    ext = name.rsplit(".", 1)[1] if "." in name and " " not in name else ""
    if ext in ("jsonl", "ndjson"):
        return _json_lines_problem(raw)
    declared = ext in ("json", "geojson")
    if not declared and not _JSON_OPENING.match(raw):
        return None
    try:
        strict_json(raw.strip())
        return None
    except json.JSONDecodeError as exc:
        if not declared and exc.msg == "Extra data":
            return _json_lines_problem(raw)
        return f"JSON rejected: {exc}"
    except (ValueError, RecursionError) as exc:  # duplicate keys, oversize, nesting
        return f"JSON rejected: {exc or type(exc).__name__}"


def _json_lines_problem(raw: str) -> str | None:
    for number, line in enumerate(raw.splitlines(), 1):
        if line.strip():
            try:
                strict_json(line)
            except (ValueError, RecursionError) as exc:
                return f"JSON Lines rejected at line {number}: {exc or type(exc).__name__}"
    return None

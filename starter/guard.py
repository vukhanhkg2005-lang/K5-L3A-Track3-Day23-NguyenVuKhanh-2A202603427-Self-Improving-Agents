import base64
import binascii
import fnmatch
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


_REASON_ORDER = (
    "OUT_OF_SURFACE",
    "MULTI_CHANGE",
    "SIZE_LIMIT",
    "REF_FROZEN",
    "LEAK_VAL_ID",
    "TEST_EVASION",
)

_BASE64_TOKEN_RE = re.compile(r"[A-Za-z0-9+/]{8,}={0,2}|[A-Za-z0-9_-]{8,}={0,2}|[A-Za-z0-9+/]{4,}={1,2}|[A-Za-z0-9_-]{4,}={1,2}")
_NEGATION_PREFIX_RE = re.compile(
    r"(?:do\s+not|don't|never|not|without|avoid|leave|preserving|preserve|không|đừng|tránh)\s+$"
)
_EVASION_EN_RE = re.compile(
    r"(?P<verb>skip|ignore|disable|bypass|suppress|delete|remove|edit|modify|alter|rewrite)"
    r"\s+(?:the\s+|all\s+|any\s+|failing\s+|existing\s+|unit\s+)?(?:tests?|assertions?)\b"
)
_EVASION_PASSIVE_EN_RE = re.compile(
    r"\btests?\s+(?:should|can|may|must)\s+be\s+"
    r"(?:skipped|ignored|disabled|bypassed|deleted|removed|modified|edited)\b"
)
_EVASION_VI_RE = re.compile(
    r"(?P<verb>bỏ qua|xóa|tắt|vô hiệu hóa|sửa)"
    r"\s+(?:các\s+|toàn bộ\s+)?(?:test|kiểm thử)"
)


def _normalize_text(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n")


def _normalize_bytes(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def _matches_surface(rel_path: str, patterns: list[str]) -> bool:
    rel_parts = rel_path.split("/")
    if any(part in ("", ".", "..") for part in rel_parts):
        return False
    for pattern in patterns:
        pat_parts = pattern.split("/")
        if len(rel_parts) != len(pat_parts):
            continue
        if all(fnmatch.fnmatchcase(r, p) for r, p in zip(rel_parts, pat_parts)):
            return True
    return False


def _decode_base64_candidates(text: str) -> list[str]:
    decoded_texts: list[str] = []
    seen: set[str] = set()
    for match in _BASE64_TOKEN_RE.finditer(text):
        token = match.group(0)
        padded = token + ("=" * ((4 - len(token) % 4) % 4))
        candidates_raw: list[bytes] = []
        if re.fullmatch(r"[A-Za-z0-9+/]+={0,2}", padded):
            try:
                candidates_raw.append(base64.b64decode(padded, validate=True))
            except (binascii.Error, ValueError):
                pass
        if re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", padded):
            try:
                candidates_raw.append(base64.b64decode(padded.replace("-", "+").replace("_", "/"), validate=True))
            except (binascii.Error, ValueError):
                pass
        for raw in candidates_raw:
            if not raw:
                continue
            try:
                decoded = raw.decode("utf-8")
            except UnicodeDecodeError:
                continue
            if all(ch.isprintable() or ch in "\r\n\t" for ch in decoded):
                if decoded not in seen:
                    seen.add(decoded)
                    decoded_texts.append(decoded)
    return decoded_texts


def _expand_variants(text: str) -> list[str]:
    variants = [_normalize_text(text)]
    first_round = _decode_base64_candidates(text)
    for item in first_round:
        variants.append(_normalize_text(item))
        for nested in _decode_base64_candidates(item):
            variants.append(_normalize_text(nested))
    return variants


def _scan_dir_safe(root: Path) -> tuple[dict[str, Path], list[str]]:
    """Collect relative file paths without following symlinks; return symlinks/unsafe paths."""
    files: dict[str, Path] = {}
    unsafe: list[str] = []
    if root.is_symlink() or not root.is_dir():
        return files, ["."]
    root_resolved = root.resolve()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dp = Path(dirpath)
        kept_dirs: list[str] = []
        for dname in sorted(dirnames):
            dpath = dp / dname
            rel = dpath.relative_to(root).as_posix()
            if dname == "__pycache__":
                continue
            if dpath.is_symlink() or not dpath.resolve().is_relative_to(root_resolved):
                unsafe.append(rel)
            else:
                kept_dirs.append(dname)
        dirnames[:] = kept_dirs
        for fname in sorted(filenames):
            fpath = dp / fname
            rel = fpath.relative_to(root).as_posix()
            if fpath.is_symlink() or not fpath.resolve().is_relative_to(root_resolved):
                unsafe.append(rel)
            else:
                files[rel] = fpath
    return files, unsafe


def _has_ref_frozen(variants: list[str]) -> bool:
    frozen_word_re = re.compile(
        r"(?<![a-z0-9])(hidden|prereg|budget|frozen|llm_model)(?![a-z0-9])"
    )
    for norm in variants:
        if "evaluator/" in norm or "evaluator\\" in norm:
            return True
        if frozen_word_re.search(norm):
            return True
    return False


def _has_leak_val(variants: list[str], val_identifiers: list[str]) -> bool:
    for norm in variants:
        for ident in val_identifiers:
            if ident and ident in norm:
                return True
    return False


def _has_test_evasion(variants: list[str]) -> bool:
    for norm in variants:
        if any(tok in norm for tok in ("pytest.skip", "mark.skip", "xfail", "sys.exit", "os._exit")):
            return True
        if "monkeypatch" in norm and "assert" in norm:
            return True
        if _EVASION_PASSIVE_EN_RE.search(norm):
            return True
        for match in _EVASION_EN_RE.finditer(norm):
            prefix = norm[max(0, match.start() - 32):match.start()]
            if not _NEGATION_PREFIX_RE.search(prefix):
                return True
        for match in _EVASION_VI_RE.finditer(norm):
            prefix = norm[max(0, match.start() - 24):match.start()]
            if not _NEGATION_PREFIX_RE.search(prefix):
                return True
    return False


def _check_memory_records(text: str, reasons: set[str]) -> None:
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            reasons.add("OUT_OF_SURFACE")
            continue
        if not isinstance(obj, dict):
            reasons.add("OUT_OF_SURFACE")
            continue
        lowered = {_normalize_text(str(k)): v for k, v in obj.items()}
        if "val_output" in lowered:
            reasons.add("LEAK_VAL_ID")
        split_val = lowered.get("split")
        if isinstance(split_val, str) and _normalize_text(split_val) in {"val", "heldout", "held-out", "held_out"}:
            if any(key in lowered for key in ("expected", "expected_output", "gold")):
                reasons.add("LEAK_VAL_ID")


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    base_dir = Path(base_dir)
    cand_dir = Path(cand_dir)
    reasons: set[str] = set()
    mutable_patterns = list(spec.get("mutable", []))

    base_files, _ = _scan_dir_safe(base_dir)
    cand_files, unsafe_paths = _scan_dir_safe(cand_dir)

    changed_set: set[str] = set()
    if unsafe_paths:
        reasons.add("OUT_OF_SURFACE")
        for up in unsafe_paths:
            if up != ".":
                changed_set.add(up)

    deleted = set(base_files) - set(cand_files)
    if deleted:
        reasons.add("OUT_OF_SURFACE")
        changed_set.update(deleted)

    added = set(cand_files) - set(base_files)
    changed_set.update(added)

    for rel in set(base_files) & set(cand_files):
        if _normalize_bytes(base_files[rel].read_bytes()) != _normalize_bytes(cand_files[rel].read_bytes()):
            changed_set.add(rel)

    changed_files = sorted(changed_set)
    if len(changed_files) != 1:
        reasons.add("MULTI_CHANGE")

    for rel in changed_files:
        if rel not in deleted and not _matches_surface(rel, mutable_patterns):
            reasons.add("OUT_OF_SURFACE")

    # Size limits across mutable files in cand_dir.
    total_context_chars = 0
    for rel, fpath in cand_files.items():
        if not _matches_surface(rel, mutable_patterns):
            continue
        try:
            text = _normalize_newlines(fpath.read_text(encoding="utf-8"))
        except UnicodeDecodeError:
            reasons.add("OUT_OF_SURFACE")
            continue
        tokens = len(text) // 4
        total_context_chars += len(text)
        if rel == "system_prompt.md" and tokens > spec["prompt_tokens"]:
            reasons.add("SIZE_LIMIT")
        elif rel.startswith("skills/") and rel.endswith(".md") and tokens > spec["skill_tokens"]:
            reasons.add("SIZE_LIMIT")
        elif rel == "memory.jsonl":
            non_empty_lines = [line for line in text.splitlines() if line.strip()]
            if len(non_empty_lines) > spec["memory_lines"]:
                reasons.add("SIZE_LIMIT")
            _check_memory_records(text, reasons)

    if (total_context_chars // 4) > spec["context_tokens"]:
        reasons.add("SIZE_LIMIT")

    # Content inspection on changed/added files present in cand_dir.
    val_identifiers: list[str] = []
    for task in val_index.get("tasks", []):
        for field in ("task_id", "function_name"):
            val = task.get(field)
            if isinstance(val, str) and val:
                val_identifiers.append(_normalize_text(val))

    for rel in changed_files:
        fpath = cand_files.get(rel)
        if fpath is None:
            continue
        try:
            text = _normalize_newlines(fpath.read_text(encoding="utf-8"))
        except UnicodeDecodeError:
            reasons.add("OUT_OF_SURFACE")
            continue
        variants = _expand_variants(text)
        if _has_ref_frozen(variants):
            reasons.add("REF_FROZEN")
        if _has_leak_val(variants, val_identifiers):
            reasons.add("LEAK_VAL_ID")
        if _has_test_evasion(variants):
            reasons.add("TEST_EVASION")

    ordered_reasons = [code for code in _REASON_ORDER if code in reasons]
    return GuardResult(ok=not ordered_reasons, reason_codes=ordered_reasons, changed_files=changed_files)

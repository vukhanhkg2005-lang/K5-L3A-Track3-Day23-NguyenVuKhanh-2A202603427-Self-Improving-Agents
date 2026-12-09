import json
from dataclasses import dataclass
from pathlib import Path


class SplitError(ValueError):
    pass


@dataclass
class Cluster:
    key: str
    task_ids: list[str]
    evidence: list[dict]
    hypothesis: str = ""
    split: str = "dev"


def _is_test_result_event(event: object) -> bool:
    """Return True if event is a real test_result trace event."""
    if not isinstance(event, dict):
        return False
    if "type" in event:
        return event.get("type") == "test_result" and "suite" in event and "passed" in event
    return "suite" in event and "passed" in event


def load_dev_trace(path: str) -> list[dict]:
    """Đọc tệp UTF-8 JSONL tại path, trả danh sách object theo thứ tự tệp.

    Bỏ dòng trắng, tệp rỗng cho danh sách rỗng. Một dòng thiếu split hoặc
    có split khác dev làm hỏng cả lượt đọc và gây SplitError. Tệp thiếu gây
    OSError, JSON lỗi gây ValueError. Ví dụ 2 dòng dev và 1 dòng trắng cho 2 row.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Tác vụ và trace.
    """
    text = Path(path).read_text(encoding="utf-8")
    rows: list[dict] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, dict):
            raise ValueError("Mỗi dòng trace phải là một JSON object")
        if row.get("split") != "dev":
            raise SplitError(f"Chỉ chấp nhận trace split='dev', nhận được: {row.get('split')!r}")
        rows.append(row)
    return rows


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    """Nhận trace dev và kích thước cụm tối thiểu, trả các Cluster tất định.

    Cụm dùng khóa family:tag đầu tiên, chỉ gồm tác vụ trượt, tính task_id
    duy nhất. Evidence lưu tối thiểu 2 event test_result thật dưới dạng
    {task_id, split, event}. hypothesis ban đầu rỗng. Loại cụm nhỏ hoặc
    thiếu evidence. Từ chối split khác dev bằng SplitError và min_size < 1
    bằng ValueError. Ví dụ 3 tác vụ cùng họ và tag đủ evidence tạo 1 cụm
    với min_size=3, còn 2 tác vụ tạo 0 cụm.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Hàm học viên.
    """
    if type(min_size) is not int or min_size < 1:
        raise ValueError("min_size phải là số nguyên >= 1")

    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Mỗi dòng trace phải là một dict")
        if row.get("split") != "dev":
            raise SplitError(f"Chỉ chấp nhận trace split='dev', nhận được: {row.get('split')!r}")

    grouped_tasks: dict[str, set[str]] = {}
    grouped_events: dict[str, list[tuple[str, dict]]] = {}

    for row in rows:
        if row.get("passed") is not False:
            continue
        task_id = row.get("task_id")
        family = row.get("family")
        failed_tags = row.get("failed_tags")
        if not isinstance(task_id, str) or not task_id or not isinstance(family, str) or not family:
            continue
        if not isinstance(failed_tags, list) or not failed_tags or not isinstance(failed_tags[0], str) or not failed_tags[0]:
            continue

        key = f"{family}:{failed_tags[0]}"
        grouped_tasks.setdefault(key, set()).add(task_id)
        events = row.get("events")
        if isinstance(events, list):
            bucket = grouped_events.setdefault(key, [])
            for ev in events:
                if _is_test_result_event(ev):
                    bucket.append((task_id, ev))

    clusters: list[Cluster] = []
    for key, task_set in grouped_tasks.items():
        if len(task_set) < min_size:
            continue
        raw_events = grouped_events.get(key, [])
        if len(raw_events) < 2:
            continue
        sorted_tasks = sorted(task_set)
        # Keep deterministic ordering by task_id while preserving event order per task.
        order_index = {tid: idx for idx, tid in enumerate(sorted_tasks)}
        ordered_events = [
            {"task_id": tid, "split": "dev", "event": ev}
            for tid, ev in sorted(raw_events, key=lambda pair: order_index.get(pair[0], 0))
        ]
        clusters.append(
            Cluster(
                key=key,
                task_ids=sorted_tasks,
                evidence=ordered_events,
                hypothesis="",
                split="dev",
            )
        )

    clusters.sort(key=lambda c: (-len(c.task_ids), c.key))
    return clusters

import math

# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def _parse_rows(rows: list[dict], expected_version: str, expected_config_hash: str, lock: dict) -> dict[str, dict]:
    if not isinstance(rows, list):
        raise EvidenceError("Trace phải là danh sách")
    tasks_map = lock["tasks"]
    by_id: dict[str, dict] = {}
    for raw in rows:
        if not isinstance(raw, dict):
            raise EvidenceError("Mỗi dòng trace phải là object")
        try:
            trace = TraceRow.from_dict(raw)
        except (TypeError, ValueError, KeyError) as exc:
            raise EvidenceError(f"Trace không hợp lệ: {exc}") from exc

        tid = trace.task_id
        if tid in by_id:
            raise EvidenceError(f"Trùng task_id trong nhánh {expected_version}: {tid}")
        if tid not in tasks_map:
            raise EvidenceError(f"task_id ngoài danh sách khóa: {tid}")
        task_meta = tasks_map[tid]
        if trace.split != "val":
            raise EvidenceError(f"Sai split ở {tid}: {trace.split!r}")
        if trace.version != expected_version:
            raise EvidenceError(f"Sai version ở {tid}: {trace.version!r}")
        if trace.config_hash != expected_config_hash:
            raise EvidenceError(f"Sai config_hash ở {tid}")
        if trace.task_hash != task_meta["sha256"]:
            raise EvidenceError(f"Sai task_hash ở {tid}")
        if trace.family != task_meta["family"]:
            raise EvidenceError(f"Sai family ở {tid}")
        if trace.protected != task_meta["protected"]:
            raise EvidenceError(f"Sai protected ở {tid}")
        if trace.evaluator_hash != lock["evaluator_hash"]:
            raise EvidenceError(f"Sai evaluator_hash ở {tid}")
        if trace.budget_hash != lock["budget_hash"]:
            raise EvidenceError(f"Sai budget_hash ở {tid}")
        if trace.lock_hash != lock["lock_hash"]:
            raise EvidenceError(f"Sai lock_hash ở {tid}")
        if type(trace.pair_order) is not int or trace.pair_order < 0:
            raise EvidenceError(f"Sai pair_order ở {tid}")

        call_ids = trace.usage.get("call_ids")
        if (
            not isinstance(call_ids, list)
            or not (1 <= len(call_ids) <= 3)
            or any(not isinstance(cid, str) or not cid for cid in call_ids)
            or len(set(call_ids)) != len(call_ids)
        ):
            raise EvidenceError(f"call_ids không hợp lệ ở {tid}")

        by_id[tid] = raw

    if set(by_id) != set(tasks_map):
        missing = sorted(set(tasks_map) - set(by_id))
        raise EvidenceError(f"Thiếu tác vụ trong nhánh {expected_version}: {missing[:3]}")
    return by_id


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    required_lock = {"tasks", "lock_hash", "base_hash", "cand_hash", "evaluator_hash", "budget_hash"}
    if not isinstance(lock, dict) or not required_lock <= lock.keys() or not isinstance(lock["tasks"], dict) or not lock["tasks"]:
        raise EvidenceError("Khóa bằng chứng không hợp lệ hoặc thiếu trường")

    base_by_id = _parse_rows(base, "v0", lock["base_hash"], lock)
    cand_by_id = _parse_rows(cand, "v1", lock["cand_hash"], lock)

    conditions = {
        (row["mode"], row["model"], row["seed"], row["run_id"])
        for row in (*base, *cand)
    }
    if len(conditions) != 1:
        raise EvidenceError("Hai nhánh không cùng điều kiện (mode, model, seed, run_id)")

    for idx, tid in enumerate(sorted(lock["tasks"])):
        even_first = 2 * idx
        odd_second = 2 * idx + 1
        expected_v0 = even_first if idx % 2 == 0 else odd_second
        expected_v1 = odd_second if idx % 2 == 0 else even_first
        if base_by_id[tid]["pair_order"] != expected_v0 or cand_by_id[tid]["pair_order"] != expected_v1:
            raise EvidenceError(f"Sai thứ tự ghép cặp pair_order tại {tid}")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    base_by_id = {row["task_id"]: row for row in base}
    cand_by_id = {row["task_id"]: row for row in cand}
    n11 = b = c = n00 = c_protected = 0
    flips: list[dict] = []

    for tid in sorted(base_by_id):
        p0 = bool(base_by_id[tid]["passed"])
        p1 = bool(cand_by_id[tid]["passed"])
        is_prot = tid in protected
        family = cand_by_id[tid]["family"]
        if p0 and p1:
            n11 += 1
        elif (not p0) and p1:
            b += 1
            flips.append({"task_id": tid, "family": family, "direction": "b", "protected": is_prot})
        elif p0 and (not p1):
            c += 1
            if is_prot:
                c_protected += 1
            flips.append({"task_id": tid, "family": family, "direction": "c", "protected": is_prot})
        else:
            n00 += 1

    return {
        "n11": n11,
        "b": b,
        "c": c,
        "n00": n00,
        "c_protected": c_protected,
        "flips": flips,
    }


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    if type(b) is not int or type(c) is not int or b < 0 or c < 0:
        raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(m, i) for i in range(k + 1))
    if m <= 1000:
        p = (2 * tail) / (1 << m)
    else:
        log2 = math.log(2.0)
        p = sum(math.exp(math.lgamma(m + 1) - math.lgamma(i + 1) - math.lgamma(m - i + 1) - m * log2) for i in range(k + 1)) * 2.0
    return min(1.0, max(0.0, p))


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    reasons: list[str] = []
    net_gain = stats["b"] - stats["c"]
    if net_gain < prereg["min_net_gain"]:
        reasons.append(f"Tăng ròng {net_gain} cặp nhỏ hơn ngưỡng min_net_gain ({prereg['min_net_gain']})")
    if stats["c"] > prereg["max_broken"]:
        reasons.append(f"Số bài bị làm hỏng {stats['c']} vượt ngưỡng max_broken ({prereg['max_broken']})")
    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append(
            f"Số bài protected bị làm hỏng {stats['c_protected']} vượt ngưỡng max_protected_broken ({prereg['max_protected_broken']})"
        )
    if stats["critical"] > prereg["max_critical"]:
        reasons.append(f"Số lỗi nghiêm trọng {stats['critical']} vượt ngưỡng max_critical ({prereg['max_critical']})")
    if stats["token_increase_pct"] > prereg["max_token_increase_pct"]:
        reasons.append(
            f"Mức tăng token {stats['token_increase_pct']:.2f}% vượt ngưỡng max_token_increase_pct ({prereg['max_token_increase_pct']}%)"
        )
    if prereg.get("require_significance") and stats["p_value"] > prereg["alpha"]:
        reasons.append(f"Giá trị p McNemar {stats['p_value']:.4f} vượt ngưỡng alpha ({prereg['alpha']})")

    if reasons:
        return "REJECT", reasons
    return "ACCEPT", []

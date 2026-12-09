# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `LLM_MODE=mock`, model `qwen/qwen3-coder-30b-a3b-instruct` (tổng 110 lượt gọi trong `results/llm_usage.jsonl`: 46.130 prompt tokens, 8.075 completion tokens, chi phí thực tế `0 USD`, `network_calls = 0`). |
| Lý do chọn ngưỡng trước val | Khóa trước val theo ngưỡng chuẩn trong khoảng cho phép (`docs/BENCHMARK.md`): `min_net_gain = 4` (tăng ròng tối thiểu +10 pp trên 40 cặp để tránh nhiễu mẫu nhỏ), `max_broken = 2` (giới hạn hồi quy tối đa 2 tác vụ), `max_protected_broken = 0` và `max_critical = 0` (không chấp nhận hỏng bài quan trọng hay lỗi nghiêm trọng), `max_token_increase_pct = 20` (tránh nhồi context), `require_significance = false` với `alpha = 0,10` (luôn tính và báo cáo McNemar p-value và bootstrap CI 90% nhưng không chặn cứng ở cỡ mẫu n=40), `smoke_required = 3` (đủ 3/3 smoke trước khi đổi ACTIVE). |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không. Ứng viên `v1` tự xây dựng hoàn toàn từ bằng chứng `dev` và cấu hình `v0` thông qua `submission/idea.json` và `python run.py propose` (`used_example: false`, `edited_by_human: false`). |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 3de01f71cd23e836ec3d605fc32f4698ecc68f0ca4c06155605b6e022a3c86f3 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 15.0 pp |
| Dự đoán Δtoken | 10.0 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 19 / 7 / 1 / 13 |
| Hồi quy protected | 0 |
| Δpass | 15,00 pp |
| McNemar exact p | 0,0703 |
| Khoảng tin cậy 90 % | 5,00 đến 25,00 pp |
| Δtoken | 10,73 % |
| Quyết định | ACCEPT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | `candidates/v1.diff` chỉ sửa 1 tệp `system_prompt.md`, nối thêm 2 câu: (1) *"For chunking, keep the final partial batch and reject empty input and nonpositive size."* dựa trên 3 tác vụ cụm `chunk:edge_empty` (`dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf`) — qua test `visible` nhưng trượt `evaluator` với nhãn `edge_empty` do `issue.md` yêu cầu giữ phần dư cuối và từ chối đầu vào rỗng / `size <= 0`; (2) *"For moving averages, reject a nonpositive window and a window longer than the input, including empty input."* dựa trên 3 tác vụ cụm `moving_average:edge_window` (`dev-moving-average-67f4d2b7bd`, `dev-moving-average-e03ee8f35c`, `dev-moving-average-fb26dc304b`) — trượt `evaluator` với nhãn `edge_window` do thiếu kiểm tra `window <= 0` hoặc `window > len(items)` kể cả khi đầu vào rỗng. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | Quyết định **`ACCEPT`** (`exit_code = 0`), thỏa toàn bộ ngưỡng đã khóa trong `PREREG.json`: tăng ròng `b − c = 7 − 1 = 6 ≥ min_net_gain (4)`; hồi quy `c = 1 ≤ max_broken (2)`; hồi quy protected `c_protected = 0 = max_protected_broken (0)`; lỗi nghiêm trọng `critical = 0 = max_critical (0)`; mức tăng token `+10,73% ≤ max_token_increase_pct (20%)`; `require_significance = false` (với `alpha = 0,10`, giá trị quan sát `p = 0,0703 < 0,10`, khoảng tin cậy bootstrap 90% `[5,00; 25,00] pp` nằm hoàn toàn trên 0). Sau khi được người học phê duyệt tường minh (`release --approve`), hệ thống đã chạy smoke `3/3`, sau đó `rollback-drill` khôi phục `ACTIVE` về `v0` (`smoke 3/3`, `state_restored: true`, `incompatible_blocked: true`) và `freeze` chốt commit `f9cde60cb70ca966f40d311650a9db20dd52cd16`. |
| Δpass và Δtoken: dự đoán so với đo thật | Dự đoán trước val: `Δpass = +15,0 pp`, `Δtoken = +10,0 %`. Kết quả đo thực trên 40 tác vụ val: `v0` đạt 20/40, `v1` đạt 26/40, cho **`Δpass = +15,00 pp`** (khớp chính xác dự đoán); token trung bình tăng từ `466,55` lên `516,625` token/tác vụ (`+50,075` token/tác vụ), tức **`Δtoken = +10,73 %`** (sát dự đoán `+10,0 %`). Tách theo thành phần trên trace val: `prompt_tokens` tăng từ `396,875` lên `445,875` (`+49,000` token/tác vụ, chiếm **97,85%** mức tăng do 2 câu hướng dẫn nối thêm vào `system_prompt.md`), còn `completion_tokens` tăng từ `69,675` lên `70,750` (`+1,075` token/tác vụ, chiếm **2,15%**). |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | Tổng cộng có 8 cặp đổi kết quả: **`b = 7` bài cải thiện (`v0` trượt → `v1` đạt)** gồm 4 bài nhóm `chunk` (`val-chunk-09ac7d7dec`, `val-chunk-0cb759c88b`, `val-chunk-89d0ae5397` [protected], `val-chunk-aca6163b3d`), 1 bài `normalize_name` (`val-normalize-name-9e8f1ddaab`), 1 bài `parse_ts` (`val-parse-ts-8ddd7cdd5c`), 1 bài `round_money` (`val-round-money-a9c0827bec`); và **`c = 1` bài bị làm hỏng (`v0` đạt → `v1` trượt)** là **`val-merge-config-70676c0963`** thuộc nhóm `merge_config` (`protected: false`, trượt nhãn `edge_none` ở evaluator). Điều này cho thấy việc thêm chỉ dẫn chung vào `system_prompt.md` có thể tạo nhiễu nhẹ cho tác vụ thuộc họ khác (`merge_config`) dù không làm hỏng bài protected. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | (1) **Kích thước mẫu nhỏ:** `n = 40` cặp và chỉ có `m = b + c = 8` cặp bất đồng nên khoảng tin cậy bootstrap 90% còn rộng (`[5,00; 25,00] pp`) và lực kiểm định McNemar hạn chế; (2) **Thiên lệch lựa chọn ứng viên (selection bias):** nếu thử nhiều ứng viên liên tiếp trên cùng tập `val` rồi giữ bản tốt nhất, `val` mất tính độc lập và dễ phóng đại mức cải thiện thực; (3) **Giới hạn của chế độ `mock` và 1 vòng thí nghiệm:** bộ phản hồi `mock` nhạy theo mẫu từ khóa cố định, và ở `n00 = 13` vẫn còn 5 bài `moving_average` và 5 bài `dedupe` chưa đạt nên kết quả này chưa kết luận được khả năng tổng quát hóa trên LLM live hay dữ liệu mới. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | **CHƯA ĐO** (tập held-out do giảng viên chấm độc lập sau khi `FREEZE.json` được tạo trên cả `v0` và ứng viên `v1` đã khóa). |
| Bước tiếp theo và cách kiểm chứng | Vì vòng 1 đạt `ACCEPT` nhưng trong 13 tác vụ cùng trượt (`n00`) vẫn còn 5 bài `dedupe`, 5 bài `moving_average`, 1 `chunk`, 1 `merge_config` và 1 `paginate`: (1) nếu tiếp tục vòng cải tiến mới từ `v1`, nên tách rule theo họ tác vụ bằng `add_skill` (ví dụ skill riêng cho `dedupe` dựa trên cụm `dedupe:edge_order` ở dev và tinh chỉnh điều kiện `moving_average`) để tránh làm nhiễu họ `merge_config` trong `system_prompt.md`, đồng thời kiểm chứng lại bằng khóa `PREREG` mới và đo trên tập `val` / `held-out` độc lập; (2) nếu ở kịch bản `REJECT`, phải giữ nguyên `ACTIVE` ở `v0`, đối chiếu nguyên nhân vi phạm ngưỡng (`b−c`, `c`, `c_protected`, hoặc `Δtoken`) để thu hẹp phạm vi chỉ dẫn thay vì nới ngưỡng hay sửa `v1` trực tiếp trên cùng tập `val`. |

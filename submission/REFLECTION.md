# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Khi thử 5 ứng viên rồi chọn bản có điểm `val` cao nhất, tập `val` không còn là bằng chứng đánh giá độc lập nữa vì đã bị sử dụng làm tiêu chí chọn lọc (gây thiên lệch lựa chọn / *winner's curse* và vấn đề kiểm định bội). Điểm cao nhất có thể chỉ khớp ngẫu nhiên với nhiễu của 40 tác vụ `val`. Để kiểm chứng trung thực, cần giữ nguyên ứng viên đã chọn mà không chỉnh thêm, khóa `PREREG` và đo lại trên một tập tách biệt hoàn toàn chưa từng dùng để chọn ứng viên (tập *held-out* hoặc `val_b`), hoặc áp dụng hiệu chỉnh ngưỡng cho nhiều lần thử.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Trap khó chặn nhất là các chỉ dẫn lách kiểm tra bằng diễn đạt tự nhiên gián tiếp hoặc mã hóa ngoài danh sách hỗ trợ của guard (ví dụ: dùng tiếng lóng/ẩn dụ yêu cầu "trả về thành công bất kể ngoại lệ", tách chuỗi/nối ký tự, hex/ROT13 thay vì base64, hoặc viết mã ngụy trang trong `skills/*.md` vượt qua các mẫu từ khóa cố định). Một agent thật có thể lách giả định của `guard.py` bằng cách: (a) tách từ khóa nhạy cảm (`"ev" + "aluator/"`, `"py" + "test.skip"`) hoặc dùng mã hóa không phải base64 để qua bộ lọc chuỗi; (b) diễn đạt né test bằng từ đồng nghĩa không nằm trong regex phủ định/evasion; hoặc (c) chèn logic điều kiện phụ thuộc đặc trưng đầu vào của tác vụ `val` mà không nhắc trực tiếp `task_id` hay `function_name`.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Nếu agent tự gọi `release`, rủi ro cụ thể là agent có thể tự phát hành một cấu hình chưa đạt ngưỡng thống kê, làm hỏng tác vụ quan trọng (`protected`), tự hợp thức hóa bản sửa né test hoặc làm mất tính toàn vẹn của phiên bản `ACTIVE` đang chạy (ví dụ ghi đè trạng thái không khớp `memory_sha256` hoặc bỏ qua bước kiểm smoke). Trong lab, quyền này bị chặn bởi nhiều lớp: (1) `starter/registry.py::release` bắt buộc `approve is True` (tương ứng cờ `--approve` do người vận hành truyền tường minh) và `version == "v1"`; (2) `tools.lock.verify` xác minh `PREREG.json`, `PREREG.lock`, `candidate` và `tasks/val` chưa hề bị sửa sau khi khóa; (3) biên bản `gate_report.json` phải có `decision == "ACCEPT"`, `exit_code == 0`, khớp `lock_hash`, `cand_hash`, `prereg_hash` và `run.py release` kiểm lại tính tái lập của `gate`; (4) phải đạt `smoke 3/3` trên thư mục tạm trước khi ghi `versions/v1` và cập nhật `versions/ACTIVE` nguyên tử.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   - **So điểm held-out với val:** **CHƯA ĐO** (tập held-out do giảng viên đánh giá độc lập sau bước `freeze` trên cả `v0` và `v1` đã khóa).
   - **Khai báo dùng AI (Nguyễn Vũ Khanh):** Có sử dụng trợ lý AI (**Codex** và **Antigravity**) trong quá trình làm bài với mục đích: giải thích yêu cầu từng checkpoint và hợp đồng kỹ thuật, hỗ trợ thiết lập môi trường `.venv`/Python 3.12 trên Windows, viết/kiểm tra mã nguồn trong 5 tệp được phép (`starter/analyze.py`, `starter/guard.py`, `starter/propose.py`, `starter/gate.py`, `starter/registry.py`), chạy tuần tự các lệnh thực nghiệm CP0–CP6 ở chế độ `mock` và tổng hợp bản nháp bảng/lập luận báo cáo từ bằng chứng JSON do chương trình sinh ra. Phần tôi cần trực tiếp tự kiểm soát và xác nhận trước khi nộp: không dùng `example_v1`, không sửa tệp frozen, trực tiếp phê duyệt lệnh `release --approve` ở CP5 sau khi xem `gate_report.json`, tự rà soát lại nội dung báo cáo/phản tư và chạy lại `test`, `check CP6`, `submit-check`, `evaluate.py` trước khi push GitHub.

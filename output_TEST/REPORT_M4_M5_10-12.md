# Báo cáo M4/M5, 10/12/2026 (sáng)

Người phụ trách: Doan Van Tai. Báo cáo do Claude viết.

## Kết luận nhanh

Đánh giá: **ỔN**. Lần đầu chạy được cả M4 và M5 bằng model thật qua DSH. Lần 1 không đạt ca nào, lần 2 đạt **5/16 ca**. Lỗi về định dạng JSON đã hết. Phần còn lại là model (Qwen3-30B-A3B Q4) phán đoán sai, và có hai kiểu chạy lặp mới.

## Đường nối

Codex trong VS Code của tác giả viết `persistent_bridge.py`, giữ một kết nối tới kernel Colab suốt phiên thay vì gọi `colab exec` cho từng lượt. Cả 32 lượt chạy (2 lần × 16 ca) đều nhận đủ trả lời, không treo lượt nào. Bản sao của script: `tools/colab_bridge/persistent_bridge.py`.

Codex chỉ chạy các ca tổng hợp và từ chối các ca liên quan tới crash thật. Claude không tìm cách lách bộ lọc của Codex mà tự chạy các ca đó.

## Lần 1 (`runs/20261210_claude_fixed`): 0/16

- 11 ca sai kiểu JSON: `inputs_used` hoặc `evidence` là object thay vì mảng, hoặc dùng trạng thái `FAILURE` không có trong schema. Trong số đó, kết luận M5-T01 (NOT_OBSERVED) và M5-T02 (OBSERVED_SAME) vẫn đúng.
- M4-T01 không có stack nhưng model vẫn chạy `stack_frames.py` 66 lần, tới hết 600 giây.
- M4-T03 và M4-T05: model in lời gọi công cụ ra thành văn bản.
- E2-001: trả lời bằng văn xuôi và kết luận "reachable".

## Đã sửa giữa hai lần chạy (Claude, 10/12)

- Thêm `scripts/result_tool.py` cho cả M4 và M5:
  - `init` tạo `result.json` đúng kiểu từ `case.json`, ô nào cần quyết thì để `TODO` kèm các giá trị hợp lệ;
  - `check` kiểm theo schema và báo lỗi gọn kiểu `$.inputs_used: must be array, got object`.
- M4 SKILL: ghi đường dẫn tới script, cấm sửa script, mỗi script chạy tối đa hai lần, ca không có stack thì bỏ bước 1–2, chỉ đọc mã nguồn trong workspace.
- M5: thêm `observe.py --out observed.json`, cấm model tự viết file bằng chứng.
- `run_dsh.py`: yêu cầu câu trả lời cuối là JSON. Nếu model chỉ lưu `result.json` thì vẫn nhận, nhưng ghi `result_source` vào kết quả.
- Unit test M4, M5 và runner đều đạt; dry-run M4 10/10 ca, M5 6/6 ca.

## Lần 2 (`runs/20261210_claude_run2`): 5/16

| Ca | Kết quả | Ghi chú |
|---|---|---|
| E2-001-NOINPUT, M5-T04, M5-T05 | PASS | Thiếu dữ liệu, dừng đúng |
| M5-T02 | PASS | OBSERVED_SAME, chạy `toyview` thật |
| M4-T01 | PASS | REACHABLE |
| M5-T01 | FAIL | Model kết luận OBSERVED_DIFFERENT, đáp án đúng là NOT_OBSERVED |
| M5-T03 | FAIL | Model trích `input.bin` (file nhị phân) làm nguồn, bộ chấm lỗi khi đọc |
| M4-T03, T05, T08 | FAIL | Model báo SUCCESS/REACHABLE, đáp án đúng là PARTIAL vì còn điều kiện chưa xác lập |
| M4-T04 | FAIL | Model báo PARTIAL, đáp án đúng là INSUFFICIENT_INPUT |
| M4-T02 | FAIL | Model báo LINE_CONSISTENT dù ca không có stack |
| M4-T06, T07 | ERROR | Hết 600 giây: model sửa `result.json` 59 và 155 lần mà không xong |
| E2-001 | ERROR | Hết 600 giây: chạy lặp `check_lines.py` 50 lần |
| E2-018-NOSRC | ERROR | DSH thoát mã 1 |

## Bước tiếp theo đề xuất

1. Giới hạn số vòng sửa: `result_tool.py check` đếm số lần chạy và dừng sau 5 lần. Thêm lệnh `set <field> <value>` để model không phải ghi lại cả file.
2. Thêm câu luật rõ ràng vào M4 SKILL: "còn điều kiện unresolved thì POSSIBLY_REACHABLE và PARTIAL; không có stack thì NOT_CHECKED".
3. Bộ chấm: khi model trích file nhị phân, chấm FAIL kèm lý do rõ ràng thay vì lỗi đọc file.
4. E2-001 cần model mạnh hơn hoặc thêm bước gợi ý. Có thể thử model của lab khi endpoint hết lỗi 403.
5. Đồng bộ với nhóm: chưa đẩy lên repo nhóm.

## Trạng thái máy

Phiên Colab đã tắt (còn 139,25 CU). Cầu nối và `dsh web` cổng 3081 đã tắt. VM GCP đang TERMINATED. Còn lại `dsh web` do tác giả tự mở trong terminal.

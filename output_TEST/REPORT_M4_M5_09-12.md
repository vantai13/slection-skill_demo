# Báo cáo M4/M5, 09/12/2026 (đêm)

Người phụ trách: Doan Van Tai. Báo cáo do Claude viết khi tác giả đi ngủ.

## Kết luận nhanh

Đánh giá: **ỔN**. M4 và M5 đã làm xong, kiểm tra trên máy đều đạt. Chưa có kết quả chạy bằng model qua DSH, vì kênh nối từ laptop sang Colab (`colab exec` cho mỗi lượt) bị treo giữa chừng.

## Đã làm

| Phần | Nội dung | Ai làm |
|---|---|---|
| M4 v0.2 | `SKILL.md` theo 4 mục của Luân, `M4.yaml` theo 6 trường. Script `stack_frames.py`, `check_lines.py`, `callpaths.py`. M4 hỏi người gọi đúng hợp đồng API có tới được trạng thái crash không, và tự tìm đường từ API công khai | Codex; Claude sửa bước 3 và luật trạng thái |
| M5 v0.1 | `SKILL.md`, `M5.yaml`. Script `observe.py` (chạy chương trình thật trên input, có timeout và thư mục tạm), `parse_report.py`, `compare.py` | Codex phần so sánh; Claude viết `observe.py` và sửa `SKILL.md` vì Codex từ chối phần chạy |
| Schema v0.2 | `output_TEST/schema/` dùng chung cho M3/M4/M5, kèm bộ chấm `validate.py` | Codex |
| Ca thử M4 | 8 ca tổng hợp, **E2-001** (đủ dữ liệu: mã lcms 5fc56f3e và tài liệu API), **E2-018-NOSRC** (thiếu mã nguồn) | Codex; Claude làm E2-001 |
| Ca thử M5 | Thư viện nhỏ `toylib` có cài sẵn lỗi, ba harness, chương trình `toyview`. T01 NOT_OBSERVED, T02 OBSERVED_SAME, T03 OBSERVED_DIFFERENT, cả ba đã kiểm trên lần chạy thật (3/3 lần lặp). T04/T05 thiếu dữ liệu. E2-001-NOINPUT thiếu input | Claude (Codex từ chối) |
| Runner DSH | `output_TEST/run_dsh.py`: mỗi ca một workspace riêng, không chép đáp án vào workspace, chấm tự động | Codex; Claude thêm `--case-timeout` và giữ quyền chạy file |
| Cầu nối Colab | `tools/colab_bridge/`: Ollama trên Colab, DSH gọi qua `127.0.0.1:11436` | Codex; Claude thêm tự khởi động lại kernel khi bị treo |

## Kiểm tra trên máy (không dùng model)

- Unit test: M4 7/7, M5 6/6, schema và runner 9/9, cầu nối 17/17.
- Đáp án tham chiếu qua bộ chấm: M4 10/10, M5 6/6. Bộ chấm loại 5/5 bản sửa sai, kể cả bản ghi `REACHABLE` cho E2-001.
- Bộ chấm cũ v0.1 vẫn qua 12/12.
- E2-001: `check_lines.py` báo LINE_CONSISTENT (`cmsio0.c:291` là `memmove`, `:1450` là lời gọi). `callpaths.py` tìm đủ đường đọc qua `cmsOpenProfileFromMem` và các đường ghi.
- Tài liệu lcms, trang 27, ghi "MemPtr must point to a buffer of at least dwSize bytes". Harness E2-001 lấy `size` từ 4 byte cuối của input, nên trạng thái tràn cần người gọi vi phạm điều này. Đáp án M4 là PATH_INFEASIBLE.

## Chạy thật bằng model (Qwen3-30B-A3B, Ollama, Colab L4)

- Dựng model: 15 phút, trong đó cài Ollama mất 10,7 phút. Smoke test qua 3/3 bước. DSH trả lời đúng "43" sau 7 giây.
- **Lần 1:** ca E2-001 treo ở bước 6. Ollama đã trả lời trong 0,68 giây nhưng `colab exec` không mang câu trả lời về; ca kế tiếp kẹt theo. Log ở `output_TEST/M4/runs/qwen30b_colab_20261209_run1_bridge_hang/`.
- Đã thử SSH vào Colab để nối thẳng tới Ollama: bị từ chối, HTTP 403.
- **Lần 2:** thêm cơ chế tự khởi động lại kernel khi không có byte nào trong 90 giây. Ba ca M4 đầu vẫn hết 900 giây, vì lần này luồng bị kẹt sau khi đã bắt đầu nhận dữ liệu. Log ở `output_TEST/M4/runs/qwen30b_colab_20261209_run2/`.
- Một quan sát về model: ở E2-018-NOSRC, model đi tìm mã libexif không có trong workspace (glob, đọc `/src/libexif`) thay vì dừng với INSUFFICIENT_INPUT như `SKILL.md` yêu cầu. Cần nói rõ hơn ở bước 2 của M4.
- Chi phí Colab khoảng 3,5 CU, còn 145,55 CU. Phiên đã tắt.

## Bước tiếp theo đề xuất

1. Đổi kênh nối. Có hai cách:
   - dùng cầu nối Kaggle sáng nay (kết nối websocket liên tục, đã chạy được 8 ca M4); bạn mở notebook Kaggle GPU rồi dán URL;
   - hoặc viết cầu nối Colab giữ một kết nối kernel liên tục thay vì gọi `colab exec` cho từng lượt.
2. Chạy lại M4 (10 ca) và M5 (6 ca), rồi chấm bằng `validate.py`.
3. Thêm câu "không tìm mã nguồn ngoài workspace" vào M4.
4. Khi endpoint của lab hết lỗi 403, chạy lại trên model của lab để so.

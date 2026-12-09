# M4 v0.2

Người phụ trách **Doan Van Tai**.

Bundle dùng stack đã ghi nhận và hợp đồng public API để hỗ trợ triage.
`stack_frames.py` chuẩn hóa báo cáo E2 hoặc ASan. `check_lines.py` xác thực
vị trí trong snapshot C. `callpaths.py` lập chỉ mục lời gọi trực tiếp để
phân tích trạng thái chương trình thông thường.

Ví dụ lập chỉ mục với fixture chuyển chế độ từ bộ lab, chạy từ gốc repo.

```sh
/usr/bin/python3 All_Skills/M4/scripts/callpaths.py \
  --src output_TEST/M4/cases/M4-T01 --public-header api.h --target record
```

Các công cụ chỉ đọc nguồn. Kết quả kiểm tra dòng là bằng chứng đối chiếu
snapshot. Việc xác nhận revision của binary cần metadata từ lần build.
Chạy unit test bằng `/usr/bin/python3 -B -m unittest discover -s All_Skills/M4/tests`.

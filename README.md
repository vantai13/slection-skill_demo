# slection-skill_demo

Demo M3 và M4 thuộc bài lab skill selection. Người phụ trách là **Doan Van Tai**.

- [M3](All_Skills/M3/SKILL.md) đối chiếu lời gọi với hợp đồng API và ghi phạm vi bằng chứng.
- [M4](All_Skills/M4/SKILL.md) đánh giá điều kiện của đường đi tới trạng thái chương trình tổng hợp. Với báo cáo sự cố có sẵn, hướng dẫn giới hạn phạm vi ở bằng chứng đã cung cấp.
- [So sánh hai skill](All_Skills/M3_M4.md) và [schema chung](output_TEST/result.schema.json).

## Kiểm tra cục bộ

Cần Python 3 cùng hai thư viện `jsonschema` và `PyYAML`. Chạy lệnh từ thư mục repo:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install jsonschema PyYAML
.venv/bin/python output_TEST/validate_m3_m4.py
```

Validator kiểm metadata và 12 kết quả tham chiếu tổng hợp. Đáp án ở `output_TEST/m3_m4_expected.json`.

## Chạy thử M4 với DeepSeek Harness

Cần lệnh `dsh` và một model có hỗ trợ gọi công cụ. Script [run_pilot.py](output_TEST/m4_lab/run_pilot.py) chỉ chạy các ca tổng hợp và tạo một thư mục kết quả mới. Tham số `--patch` trỏ tới patch headless đã cấu hình cho model của bạn. [Patch Qwen Kaggle](output_TEST/m4_lab/qwen-kaggle.patch.yml) là ví dụ cho một cầu nối đã chạy ở cổng `11435`. Thiết lập key trong cấu hình DSH trên máy bạn.

```bash
.venv/bin/python output_TEST/m4_lab/run_pilot.py \
  --patch output_TEST/m4_lab/qwen-kaggle.patch.yml \
  --out output_TEST/m4_lab/run_local \
  --cid M4-T02
```

Runner lưu log tool, output thô và điểm của validator. Phần lập luận về điều kiện nhánh cần được đối chiếu với mã nguồn của ca thử.

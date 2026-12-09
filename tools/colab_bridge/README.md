# Colab bridge cho DeepSeek Harness

Người phụ trách **Doan Van Tai**.

DSH chạy trên laptop và gửi request OpenAI-compatible tới `http://127.0.0.1:11436/v1`. Bridge yêu cầu bearer key, kiểm tra `Host` và model ID, giới hạn body ở 1 MiB (1.048.576 byte), rồi chuyển từng request qua kernel của phiên Colab được chỉ định. Đoạn mã gửi tới kernel chỉ gọi Ollama tại `127.0.0.1:11434` và nhận body dưới dạng Base64. Bridge giữ nguyên các byte SSE, kể cả dòng trống phân cách sự kiện. Bearer key thuộc kết nối trên laptop và không đi vào kernel.

## Cách kết nối

Bridge dùng một subprocess `colab exec -s NAME -f FILE --timeout 600` cho mỗi request. Với Colab CLI 0.8.0, lệnh `exec` gọi `get_session()` để nạp phiên và làm mới runtime proxy token khi hạn còn tối đa 5 phút. CLI mở kênh kernel, chuyển từng phần stdout ra pipe và flush ngay. Bridge đọc từng dòng `API-STATUS` và `API-DATA` từ pipe, rồi dùng `API-END` để xác nhận đoạn mã đã chuyển xong phản hồi. Chọn cách này để dùng luồng xác thực và kết nối có sẵn của CLI.

Mỗi request chịu thêm chi phí khởi động CLI và import package, đọc state, mở kênh kernel và chạy lệnh chuẩn bị `/content`. Lần làm mới token hoặc kiểm tra cập nhật của CLI có thể thêm thời gian mạng. Chưa đo các chi phí này trên Colab. Khi chạy live, CLI ghi state và lịch sử phiên theo cơ chế sẵn có. Lịch sử `exec` có thể chứa request và response ở dạng Base64.

## Kiểm tra offline

```bash
/usr/bin/python3 -B -m unittest discover -v
/usr/bin/python3 -B colab_bridge.py --selftest
```

Bộ test dùng HTTP qua bộ nhớ và pipe, executor giả và subprocess Python cục bộ. Các ca host và smoke dùng response giả.

## Live test cho Claude

### Terminal 1

```bash
cd /home/vantai/inseclab/colab/dsh_bridge
MODEL='qwen3:30b-a3b-instruct-2507-q4_K_M'
colab new --gpu L4 -s dshm
colab exec -s dshm -f host_ollama.py --timeout 0 --env MODEL="$MODEL"
/usr/bin/python3 -B colab_bridge.py --session dshm --model "$MODEL" --api-key-file .colab_bridge.key
```

Chờ host in `READY <model> <seconds>s` trước khi mở bridge. Nếu cần thay context lúc khởi động server, thêm `--env CTX=...` cho lệnh host. Giá trị mặc định là 32768. Khi chạy host lại, script dùng server đang chạy với cấu hình lúc server khởi động và chạy lại pull cùng hai warm-up. Pull có heartbeat mỗi 15 giây trong stdout. Các log runtime của quá trình cài đặt, server và pull nằm lần lượt ở `/content/dsh-ollama/install.log`, `/content/dsh-ollama/ollama.log` và `/content/dsh-ollama/pull.log` khi các bước tương ứng chạy. Model được lưu dưới `/content/ollama-models`.

### Terminal 2

```bash
cd /home/vantai/inseclab/colab/dsh_bridge
MODEL='qwen3:30b-a3b-instruct-2507-q4_K_M'
/usr/bin/python3 -B smoke.py --base-url http://127.0.0.1:11436/v1 --model "$MODEL" --api-key-file .colab_bridge.key
```

Smoke in ba dòng JSON cho model list, câu trả lời streaming `43` kết thúc bằng `[DONE]` và lượt gọi tool nhận lại badge code. Mỗi dòng có trạng thái và số giây. Nếu bỏ `--api-key-file`, smoke đọc `DSH_COLAB_BRIDGE_API_KEY` trước rồi mới dùng tệp key mặc định của bridge.

### Nạp patch DSH và đóng phiên

`patch.colab.yml` định nghĩa provider `colab-bridge` với `apiKeyEnv: DSH_COLAB_BRIDGE_API_KEY`. Trong `~/.dsh/.credentials.yaml`, `refs:` là mapping từ tên tham chiếu này đến chuỗi credential. Bản ghi trong `refs:` được ưu tiên hơn biến môi trường cùng tên. Ví dụ sau dùng biến môi trường trong subshell và giả định tên này chưa có bản ghi trong `refs:`.

```bash
(
  set +x
  DSH_COLAB_BRIDGE_API_KEY="$(cat .colab_bridge.key)" || exit 1
  export DSH_COLAB_BRIDGE_API_KEY
  printf '%s\n' 'What is 17 + 26? Reply with only the number.' |
    dsh headless --patch "$PWD/patch.colab.yml" --permission-mode read-only --approval-policy never -
)
```

Khi kết thúc, kể cả khi smoke FAIL, dừng bridge bằng `Ctrl+C` ở terminal 1 rồi trả GPU bằng lệnh dưới đây.

```bash
colab stop -s dshm
```

## Giới hạn khi chạy live

- Nếu OAuth hết hiệu lực, làm mới proxy token thất bại hoặc Colab thu hồi phiên do hết hạn hay idle, CLI có thể không kết nối được. `OLLAMA_KEEP_ALIVE=60m` giữ model trong Ollama. Colab quản lý thời gian sống của phiên độc lập.
- `colab exec --timeout 600` là timeout chờ sự kiện của CLI. Bridge có deadline 600 giây cho cả subprocess sau khi lấy lock. Lỗi trước khi gửi HTTP headers trả 502. Lỗi sau khi SSE bắt đầu đóng luồng giữa chừng. Dừng subprocess cục bộ có thể để đoạn chạy đang thực thi trên kernel tiếp tục.
- Live test cần xác nhận tag model, VRAM trên L4 với context 32768, hành vi tool call của model và độ trễ thực tế.

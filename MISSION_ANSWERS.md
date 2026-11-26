# Mission Answers — Day 14

> Mục nào có `<!-- TODO -->` là phần bạn phải tự chạy lệnh và dán output thật vào. Không bịa số đo (xem RULES.md).

---

## Part 1 — Localhost vs Production

### Exercise 1.1: Anti-pattern trong `01-localhost-vs-production/develop/app.py`

| # | Anti-pattern | Dòng | Vì sao nguy hiểm |
|---|---|---|---|
| 1 | API key và `DATABASE_URL` hardcode trong code | 17-18 | Push lên GitHub là lộ secret ngay |
| 2 | Không quản lý config: `DEBUG = True`, `MAX_TOKENS = 500` cứng | 21-22 | Đổi giữa dev/staging/prod phải sửa code và build lại |
| 3 | Dùng `print()` thay vì logging có cấu trúc | 33, 38, 48 | Không có level, log aggregator không parse được |
| 4 | Log ra secret: `print(f"[DEBUG] Using key: {OPENAI_API_KEY}")` | 34 | Key nằm luôn trong log |
| 5 | Không có `/health` và `/ready` | 42 (comment) | Platform không biết agent crash để restart |
| 6 | Port cứng 8000, `host="localhost"` | 51-52 | Cloud inject `PORT`; `localhost` không nhận kết nối từ ngoài container |
| 7 | `reload=True` | 53 | Chế độ debug không dùng ở production |
| 8 | Không xử lý SIGTERM / graceful shutdown | — | Request đang chạy bị cắt khi platform tắt container |

### Exercise 1.2: Chạy bản develop

Lệnh:

```bash
cd 01-localhost-vs-production/develop
pip install -r requirements.txt
python app.py
curl.exe -X POST "http://localhost:8000/ask?question=Hello"   # Windows; Linux/WSL dùng curl
```

Output:

```text
{"answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận."}
```

Nhận xét: app chạy được nhưng chưa production-ready vì các lỗi ở 1.1 (secret hardcode, không health check, cổng cứng, không shutdown an toàn).

### Exercise 1.3: So sánh develop và production

Output gọi bản production (`python app.py` trong `production/`):

```text
> curl.exe http://localhost:8000/health
{"status":"ok","uptime_seconds":31.4,"version":"1.0.0","environment":"development","timestamp":"2026-11-26T08:12:53.415966+00:00"}

> curl.exe http://localhost:8000/ready
{"ready":true}

> curl.exe -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" --data-binary "@body.json"
HTTP/1.1 200 OK
date: Thu, 26 Nov 2026 08:17:16 GMT
server: uvicorn
content-length: 144
content-type: application/json

{"question":"Hello","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.","model":"gpt-4o-mini"}
```

Ghi chú khi chạy trên Windows PowerShell 5.1:

- Lệnh `curl.exe ... -d '{"question":"Hello"}'` trả `500 Internal Server Error`. Nguyên nhân là PowerShell làm mất dấu `"` nên server nhận `{question:Hello}`, không phải JSON hợp lệ (traceback: `JSONDecodeError ... line 1 column 2`). Tôi gửi body qua file `body.json` bằng `--data-binary "@body.json"` thì được 200.
- Quan sát thêm: `production/app.py` dòng 104 gọi `await request.json()` mà không bắt lỗi, nên JSON sai trả 500 thay vì 4xx rõ ràng. Bản Part 6 cần xử lý chỗ này (tiêu chí "xử lý lỗi").

| Feature | Develop | Production | Tại sao quan trọng? |
|---|---|---|---|
| Config | Hardcode trong code | Env vars qua `config.py` (`Settings`, `validate()` fail fast) | Đổi môi trường không sửa code, secret không nằm trong repo |
| Secrets | Key trong code, còn bị print ra log | `AGENT_API_KEY` đọc từ env, không log | Tránh lộ key qua git hoặc log |
| Health check | Không có | `/health` (liveness), `/ready` (readiness, 503 khi chưa sẵn sàng) | Platform biết khi nào restart container, khi nào route traffic |
| Logging | `print()` | JSON, không log secret | Log aggregator parse và lọc được |
| Shutdown | Đột ngột | `lifespan` + handler SIGTERM, `is_ready=False` rồi dọn dẹp | Request đang chạy được hoàn thành |
| Host/Port | `localhost:8000` cứng | `0.0.0.0` và `PORT` từ env | Chạy được trong container và trên cloud |
| Reload | Luôn bật | Chỉ bật khi `DEBUG=true` | Không bật chế độ dev ở production |

Tự kiểm tra: `OPENAI_API_KEY = "sk-..."` (develop, dòng 17) được thay bằng `os.getenv("OPENAI_API_KEY", "")` trong `production/config.py`.

---


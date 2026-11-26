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

## Part 2 — Docker

### Exercise 2.1: Câu hỏi về `02-docker/develop/Dockerfile`

1. **Base image:** `python:3.11`, bản Python đầy đủ (không phải `slim`).
2. **Working directory:** `/app`.
3. **Vì sao `COPY requirements.txt` trước:** Docker cache theo từng layer. Khi `requirements.txt` không đổi, bước `pip install` được dùng lại từ cache, sửa code không phải cài lại thư viện.
4. **CMD và ENTRYPOINT:** `CMD` là lệnh mặc định và bị ghi đè được khi chạy `docker run <image> <lệnh khác>`. `ENTRYPOINT` là phần cố định, tham số của `docker run` được nối vào sau nó.

### Exercise 2.2: Build và chạy bản develop

```text
> docker build -f 02-docker/develop/Dockerfile -t my-agent:develop .
> docker run -p 8000:8000 my-agent:develop
> curl.exe -X POST "http://localhost:8000/ask?question=Hello"
{"answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."}
```

Ghi chú: `question=What is Docker` (có dấu cách) bị curl từ chối với `URL rejected: Malformed input to a URL function`. Cần mã hoá dấu cách (`%20`) trong URL.

### Exercise 2.3: Multi-stage build

- **Stage 1 (`builder`):** `python:3.11-slim`, cài `gcc` và `libpq-dev`, rồi `pip install --user` để đưa thư viện vào `/root/.local`.
- **Stage 2 (`runtime`):** `python:3.11-slim` mới, chỉ `COPY --from=builder` thư mục `.local`, mã nguồn và `utils`. Chạy bằng user non-root `appuser`, có `HEALTHCHECK`.
- **Vì sao nhỏ hơn:** build tools (`gcc`, `libpq-dev`) nằm ở stage 1 và bị bỏ khỏi image cuối; ngoài ra dùng base `slim` thay cho bản đầy đủ.

```text
> docker build -f 02-docker/production/Dockerfile -t my-agent:advanced .
> docker images my-agent
IMAGE               ID             DISK USAGE   CONTENT SIZE   EXTRA
my-agent:advanced   bf8a86fbe698        240MB         57.4MB
my-agent:develop    7297d38ab616       1.67GB          426MB    U
```

| Image | Disk usage | Content size (nén) |
|---|---|---|
| my-agent:develop | 1.67 GB (~1670 MB) | 426 MB |
| my-agent:advanced | 240 MB | 57.4 MB |
| Chênh lệch | giảm ~86% (240 / 1670 = 14,4%) | giảm ~87% (57,4 / 426 = 13,5%) |

Số liệu đo bằng `docker images` trên máy của tôi. Disk usage là dung lượng image đã giải nén trên đĩa, content size là dung lượng nén của các layer. Cả hai cột đều cho thấy `advanced` nhỏ hơn bản develop khoảng 7 lần và dưới ngưỡng 500 MB.

### Exercise 2.4: Stack docker-compose

Lệnh chạy (có `-p` để không trùng tên project với Part 5 và Part 7):

```text
> docker compose -p k5-day14-docker up -d --build
> docker compose -p k5-day14-docker ps
NAME                       IMAGE                   COMMAND                  SERVICE   CREATED          STATUS                    PORTS
k5-day14-docker-agent-1    k5-day14-docker-agent   "uvicorn main:app --…"   agent     30 seconds ago   Up 18 seconds (healthy)   8000/tcp
k5-day14-docker-nginx-1    nginx:alpine            "/docker-entrypoint.…"   nginx     30 seconds ago   Up 17 seconds             0.0.0.0:80->80/tcp, [::]:80->80/tcp, 0.0.0.0:443->443/tcp, [::]:443->443/tcp
k5-day14-docker-qdrant-1   qdrant/qdrant:v1.9.0    "./entrypoint.sh"        qdrant    30 seconds ago   Up 28 seconds (healthy)   6333-6334/tcp
k5-day14-docker-redis-1    redis:7-alpine          "docker-entrypoint.s…"   redis     30 seconds ago   Up 28 seconds (healthy)   6379/tcp
```

Bốn service được start: `nginx`, `agent`, `redis`, `qdrant`. Chỉ `nginx` mở cổng ra ngoài (80 và 443). `agent`, `redis`, `qdrant` chỉ nằm trong network `internal`, nên client không gọi thẳng vào được. `agent` chỉ khởi động sau khi `redis` và `qdrant` healthy (`depends_on` với `condition: service_healthy`).

Sơ đồ các service:

```text
                 ┌──────────── network: internal ────────────┐
Client ──▶ Nginx :80 ──▶ Agent :8000 ──▶ Redis  :6379
 (host)    (rate limit,        │
           reverse proxy)      └────────▶ Qdrant :6333
```

Kết quả test qua Nginx (cổng 80, không gọi thẳng agent):

```text
> curl.exe -i http://localhost/health
HTTP/1.1 200 OK
Server: nginx
Date: Thu, 26 Nov 2026 08:54:59 GMT
Content-Type: application/json
Content-Length: 96
Connection: keep-alive
X-Frame-Options: DENY
X-Content-Type-Options: nosniff
X-XSS-Protection: 1; mode=block

{"status":"ok","uptime_seconds":28.7,"version":"2.0.0","timestamp":"2026-11-26T08:54:59.791093"}

> curl.exe -i -X POST http://localhost/ask -H "Content-Type: application/json" --data-binary "@body.json"
HTTP/1.1 200 OK
Server: nginx
Date: Thu, 26 Nov 2026 08:55:21 GMT
Content-Type: application/json
Content-Length: 126
Connection: keep-alive
X-Frame-Options: DENY
X-Content-Type-Options: nosniff
X-XSS-Protection: 1; mode=block

{"answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}
```

Header `Server: nginx` và các header bảo mật (`X-Frame-Options`, `X-Content-Type-Options`, `X-XSS-Protection`) chứng tỏ request đi qua Nginx rồi mới tới agent. Body `/ask` được gửi qua file `body.json` để tránh lỗi quote của PowerShell (như ở Part 1).

---


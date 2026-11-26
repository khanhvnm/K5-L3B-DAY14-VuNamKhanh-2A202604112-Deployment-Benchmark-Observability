# Mission Answers — Day 14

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

## Part 3 — Cloud Deployment

- Nền tảng chính: **Railway**, deploy agent Part 6 kèm Redis.
- URL public: https://agent-production-8ac38638.up.railway.app
- Chi tiết deploy: xem [DEPLOYMENT.md](DEPLOYMENT.md)

Kết quả 4 lệnh tự kiểm (CP6):

```text
BASE=https://agent-production-8ac38638.up.railway.app
health 200
ready 200
ask no key 401
ask with key 200
```

Lỗi gặp khi deploy: chạy `railway up` ở gốc repo thì Railway build nhầm một Dockerfile Go ví dụ (`go.mod file not found`). Sửa bằng `railway up ./06-lab-complete --path-as-root --service agent`.

### So sánh `railway.toml` và `render.yaml`

| | `railway.toml` | `render.yaml` |
|---|---|---|
| Định dạng | TOML | YAML (Blueprint) |
| Phạm vi | Cách build và deploy **một service** | Khai báo **toàn bộ hạ tầng**: web service và Redis (`keyvalue`) |
| Build | `builder = "DOCKERFILE"`, `dockerfilePath` | `runtime: docker`, `rootDir: 06-lab-complete` |
| Health check | `healthcheckPath = "/health"`, `healthcheckTimeout = 30` | `healthCheckPath: /health` |
| Restart | `restartPolicyType = "ON_FAILURE"`, tối đa 3 lần | Không khai báo, nền tảng tự quản |
| Biến môi trường | Không nằm trong file, đặt bằng CLI hoặc dashboard | Khai báo trong `envVars` |
| Secret | `railway variable set AGENT_API_KEY=...` | `generateValue: true`, Render tự sinh |
| Redis | `railway add --database redis`, rồi `REDIS_URL=${{Redis.REDIS_URL}}` | `fromService` lấy `connectionString` |

Vì sao khác: Railway coi file config là cách chạy một service, còn database và biến môi trường quản lý trong project. Render Blueprint là Infrastructure as Code, dựng cả stack từ một file. Tôi chỉ deploy Railway; `render.yaml` chưa được chạy thử trên Render.

### Exercise 3.3: Pipeline Cloud Run

1. `cloudbuild.yaml` chạy 4 bước nối tiếp (`waitFor`) khi push lên `main`: **test** (`pytest tests/`) → **build** image Docker (tag `$COMMIT_SHA` và `latest`, dùng `--cache-from`).
2. → **push** image lên Container Registry → **deploy** lên Cloud Run vùng `asia-southeast1` (1–10 instance, 512Mi, timeout 60s). Test fail thì các bước sau không chạy.
3. `OPENAI_API_KEY` lấy từ Secret Manager (`--set-secrets`), không nằm trong file.
4. `service.yaml` mô tả service dạng IaC: tài nguyên, `containerConcurrency: 80`, secret, `livenessProbe` `/health` và `startupProbe` `/ready`.
5. Nhận xét: thư mục mẫu không có `tests/` và `requirements.txt`, nên bước test chưa chạy được nguyên trạng.

---

## Part 4 — API Security

Môi trường: chạy trực tiếp trên máy (Python 3.15), bản develop và production lần lượt dùng cổng 8000. Token đã che.

### Exercise 4.1: API key (`04-api-gateway/develop/app.py`)

- **Key được check ở đâu:** hàm `verify_api_key` (dòng 39-54), gắn vào `/ask` bằng `Depends(verify_api_key)`. Hàm đọc header `X-API-Key` (`APIKeyHeader`) và so với biến môi trường `AGENT_API_KEY`.
- **Sai key thì sao:** thiếu key trả **401**, key sai trả **403**. (Lưu ý: script chấm Part 6 yêu cầu cả hai trường hợp đều là 401.)
- **Rotate key:** đổi giá trị `AGENT_API_KEY` rồi khởi động lại app. Key không nằm trong code nên không phải sửa hay build lại.

Chạy bằng `AGENT_API_KEY=secret-key-123 python app.py`. Kết quả:

```text
$ curl -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question":"Hello"}'
HTTP/1.1 401 Unauthorized
date: Thu, 26 Nov 2026 09:32:29 GMT
server: uvicorn
content-length: 67
content-type: application/json

{"detail":"Missing API key. Include header: X-API-Key: <your-key>"}

$ curl -i -X POST http://localhost:8000/ask -H "X-API-Key: wrong-key" -H "Content-Type: application/json" -d '{"question":"Hello"}'
HTTP/1.1 403 Forbidden
date: Thu, 26 Nov 2026 09:32:30 GMT
server: uvicorn
content-length: 29
content-type: application/json

{"detail":"Invalid API key."}

$ curl -i -X POST http://localhost:8000/ask -H "X-API-Key: secret-key-123" -H "Content-Type: application/json" -d '{"question":"Hello"}'
HTTP/1.1 200 OK
date: Thu, 26 Nov 2026 09:32:30 GMT
server: uvicorn
content-length: 122
content-type: application/json

{"question":"Hello","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận."}
```

### Exercise 4.2: JWT (`04-api-gateway/production`)

Flow (`auth.py`): `POST /auth/token` đổi username/password lấy JWT (HS256, hết hạn sau 60 phút). Client gửi `Authorization: Bearer <token>`. Server kiểm tra chữ ký, lấy `sub` và `role` từ token, không cần tra database mỗi request. Tài khoản dùng: `student` / `demo123`.

```text
$ curl -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question":"Explain JWT"}'
HTTP/1.1 401 Unauthorized
date: Thu, 26 Nov 2026 09:32:48 GMT
server: uvicorn
www-authenticate: Bearer
content-length: 76
content-type: application/json
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin

{"detail":"Authentication required. Include: Authorization: Bearer <token>"}

$ curl -i -X POST http://localhost:8000/auth/token -H "Content-Type: application/json" -d '{"username":"student","password":"demo123"}'
HTTP/1.1 200 OK
date: Thu, 26 Nov 2026 09:32:49 GMT
server: uvicorn
content-length: 307
content-type: application/json
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin

{"access_token":"eyJhbGciOiJI...<masked>","token_type":"bearer","expires_in_minutes":60,"hint":"Include in header: Authorization: Bearer eyJhbGciOiJI...<masked>"}

$ curl -i -X POST http://localhost:8000/ask -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d '{"question":"Explain JWT"}'
HTTP/1.1 200 OK
date: Thu, 26 Nov 2026 09:32:49 GMT
server: uvicorn
content-length: 215
content-type: application/json
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin

{"question":"Explain JWT","answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic.","usage":{"requests_remaining":9,"budget_remaining_usd":2.1e-05}}
```

Ghi chú: trường `budget_remaining_usd` trong response `/ask` thực chất trả `usage.total_cost_usd` (số tiền **đã dùng**, nên tăng dần qua từng request), không phải số còn lại. Số còn lại đúng nằm ở `/me/usage` (`0.999788`).

### Exercise 4.3: Rate limiting (`rate_limiter.py`)

- **Algorithm:** sliding window (không phải token bucket). Mỗi user có một `deque` timestamp, timestamp ngoài cửa sổ 60 giây bị loại, nếu còn từ `max_requests` trở lên thì trả 429. Docstring gọi là "Sliding Window Counter", nhưng vì lưu từng timestamp nên đúng ra là sliding window log. Request bị 429 không được ghi vào cửa sổ.
- **Limit:** user (role `user`) 10 request/phút, admin 100 request/phút (`rate_limiter_user`, `rate_limiter_admin`).
- **Bypass cho admin:** không bypass hoàn toàn. `app.py` chọn limiter theo `role` trong JWT, tài khoản admin (`teacher`) dùng limiter 100 req/phút.

Vòng lặp **20 request** bằng token `student`, chạy sau khi chờ 61 giây cho cửa sổ reset. Mỗi request gọi bằng `curl -i`; dưới đây là dòng trạng thái và body của cả 20 lần:

```bash
for i in {1..20}; do
  curl -i -X POST http://localhost:8000/ask -H "Authorization: Bearer $TOKEN" \
    -H "Content-Type: application/json" -d "{\"question\":\"Test $i\"}"
  echo ""
done
```

```text
request 1  | HTTP/1.1 200 OK | {"question":"Test 1","answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic.","usage":{"requests_remaining":9,"budget_remaining_usd":4.2e-05}}
request 2  | HTTP/1.1 200 OK | {"question":"Test 2","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.","usage":{"requests_remaining":8,"budget_remaining_usd":6.1e-05}}
request 3  | HTTP/1.1 200 OK | {"question":"Test 3","answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé.","usage":{"requests_remaining":7,"budget_remaining_usd":7.7e-05}}
request 4  | HTTP/1.1 200 OK | {"question":"Test 4","answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic.","usage":{"requests_remaining":6,"budget_remaining_usd":9.8e-05}}
request 5  | HTTP/1.1 200 OK | {"question":"Test 5","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.","usage":{"requests_remaining":5,"budget_remaining_usd":0.000116}}
request 6  | HTTP/1.1 200 OK | {"question":"Test 6","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.","usage":{"requests_remaining":4,"budget_remaining_usd":0.000135}}
request 7  | HTTP/1.1 200 OK | {"question":"Test 7","answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic.","usage":{"requests_remaining":3,"budget_remaining_usd":0.000156}}
request 8  | HTTP/1.1 200 OK | {"question":"Test 8","answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic.","usage":{"requests_remaining":2,"budget_remaining_usd":0.000177}}
request 9  | HTTP/1.1 200 OK | {"question":"Test 9","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.","usage":{"requests_remaining":1,"budget_remaining_usd":0.000196}}
request 10 | HTTP/1.1 200 OK | {"question":"Test 10","answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé.","usage":{"requests_remaining":0,"budget_remaining_usd":0.000212}}
request 11 | HTTP/1.1 429 Too Many Requests | {"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":56}}
request 12 | HTTP/1.1 429 Too Many Requests | {"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":56}}
request 13 | HTTP/1.1 429 Too Many Requests | {"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":55}}
request 14 | HTTP/1.1 429 Too Many Requests | {"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":55}}
request 15 | HTTP/1.1 429 Too Many Requests | {"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":55}}
request 16 | HTTP/1.1 429 Too Many Requests | {"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":54}}
request 17 | HTTP/1.1 429 Too Many Requests | {"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":54}}
request 18 | HTTP/1.1 429 Too Many Requests | {"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":54}}
request 19 | HTTP/1.1 429 Too Many Requests | {"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":53}}
request 20 | HTTP/1.1 429 Too Many Requests | {"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":53}}
```

Output `curl -i` đầy đủ của request 1 (200):

```text
HTTP/1.1 200 OK
date: Thu, 26 Nov 2026 09:33:50 GMT
server: uvicorn
content-length: 210
content-type: application/json
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin

{"question":"Test 1","answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic.","usage":{"requests_remaining":9,"budget_remaining_usd":4.2e-05}}
```

Output `curl -i` đầy đủ của request 11 (429):

```text
HTTP/1.1 429 Too Many Requests
date: Thu, 26 Nov 2026 09:33:55 GMT
server: uvicorn
x-ratelimit-limit: 10
x-ratelimit-remaining: 0
x-ratelimit-reset: 1795685696
retry-after: 56
content-length: 98
content-type: application/json
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin

{"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":56}}
```

Quan sát khi chạm limit: 10 request đầu trả 200, `requests_remaining` giảm từ 9 về 0. Từ request 11 trả 429, có header `retry-after`, `x-ratelimit-limit`, `x-ratelimit-remaining: 0`, và `retry_after_seconds` giảm dần theo thời gian.

Tôi tự chạy lại vòng lặp 20 request trên Windows PowerShell (token `student`, body gửi qua file `ask.json`):

```powershell
1..20 | ForEach-Object {
  curl.exe -s -o NUL -w "request $_ -> HTTP %{http_code}`n" -X POST http://localhost:8000/ask -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" --data-binary "@ask.json"
}
```

```text
request 1 -> HTTP 200
request 2 -> HTTP 200
request 3 -> HTTP 200
request 4 -> HTTP 200
request 5 -> HTTP 200
request 6 -> HTTP 200
request 7 -> HTTP 200
request 8 -> HTTP 200
request 9 -> HTTP 200
request 10 -> HTTP 200
request 11 -> HTTP 429
request 12 -> HTTP 429
request 13 -> HTTP 429
request 14 -> HTTP 429
request 15 -> HTTP 429
request 16 -> HTTP 429
request 17 -> HTTP 429
request 18 -> HTTP 429
request 19 -> HTTP 429
request 20 -> HTTP 429
```

Kết quả khớp với lần chạy trên: 10 lần 200, sau đó 10 lần 429.

Kiểm tra limit của admin: gọi 20 lần liên tục bằng token `teacher` (tài khoản `teacher` / `teach456`), đếm mã HTTP bằng `sort | uniq -c`, cả 20 lần đều 200:

```text
     20 200
```

### Exercise 4.4: Cost guard (`cost_guard.py`)

Cách làm:
- Mỗi user có một `UsageRecord` đếm token đầu vào/ra theo ngày. Chi phí tính theo giá mỗi 1K token (`PRICE_PER_1K_INPUT_TOKENS`, `PRICE_PER_1K_OUTPUT_TOKENS`).
- `check_budget` chạy **trước** khi gọi LLM: vượt budget cá nhân ($1/ngày) trả **402**, vượt budget toàn hệ thống ($10/ngày) trả **503**, đạt 80% thì ghi cảnh báo.
- `record_usage` chạy **sau** khi gọi LLM để cộng dồn token và chi phí. Sang ngày mới thì `_get_record` tạo record mới (reset theo ngày).

Số liệu thật sau vòng lặp 4.3 (`GET /me/usage`; 11 request = 1 lần ở 4.2 + 10 lần 200 ở 4.3, request bị 429 không tính tiền):

```text
{"user_id":"student","date":"2026-11-26","requests":11,"input_tokens":44,"output_tokens":342,"cost_usd":0.000212,"budget_usd":1.0,"budget_remaining_usd":0.999788,"budget_used_pct":0.0}
```

Mỗi request chỉ tốn khoảng $0.00002 nên không thể chạm budget $1 bằng vài request qua HTTP. Để kiểm tra nhánh 402, tôi tạo `CostGuard(daily_budget_usd=0.0005)` trong một script riêng (không sửa code trong repo) và gọi lặp `check_budget` rồi `record_usage`:

```text
call 1: OK  cost_usd=0.00021
call 2: OK  cost_usd=0.00042
call 3: OK  cost_usd=0.00063
call 4: HTTP 402  {'error': 'Daily budget exceeded', 'used_usd': 0.00063, 'budget_usd': 0.0005, 'resets_at': 'midnight UTC'}
```

Call 3 vẫn qua vì `check_budget` kiểm tra **trước** khi gọi (lúc đó mới dùng 0.00042 < 0.0005). Sau khi ghi nhận, tổng chi phí vượt budget nên call 4 trở đi bị chặn.

#### Implement `check_budget` theo đề (Redis, $10/tháng, reset đầu tháng)

```python
from datetime import datetime, timezone

MONTHLY_BUDGET_USD = 10.0

# Kiểm tra và cộng dồn trong một script Lua để atomic
_LUA = """
local current = tonumber(redis.call('GET', KEYS[1]) or '0')
if current + tonumber(ARGV[1]) > tonumber(ARGV[2]) then
  return 0
end
redis.call('INCRBYFLOAT', KEYS[1], ARGV[1])
redis.call('EXPIRE', KEYS[1], ARGV[3])
return 1
"""


def check_budget(r, user_id: str, estimated_cost: float, now: datetime | None = None) -> bool:
    """True nếu còn budget (và đã ghi nhận chi phí), False nếu sẽ vượt."""
    now = now or datetime.now(timezone.utc)
    key = f"budget:{user_id}:{now:%Y-%m}"  # sang tháng mới là key mới
    ttl = 32 * 24 * 3600
    return r.eval(_LUA, 1, key, estimated_cost, MONTHLY_BUDGET_USD, ttl) == 1
```

Khác lời giải mẫu trong `CODE_LAB.md`: lời giải mẫu `GET` rồi mới `INCRBYFLOAT`, nên nhiều request song song có thể cùng đọc giá trị cũ và cùng lọt qua. Ở đây hai bước nằm trong một script Lua nên atomic. Tháng tính theo UTC; key chứa `YYYY-MM` nên sang tháng mới tự tính lại từ 0, TTL 32 ngày để dọn key cũ. Khi hàm trả `False`, endpoint nên trả `402 Payment Required`.

Test hàm trên Redis thật (container tạm `redis:7-alpine`):

```text
call 1: cost=4.0 -> True  spent=4
call 2: cost=4.0 -> True  spent=8
call 3: cost=4.0 -> False  spent=8
call 4: cost=2.0 -> True  spent=10
call 5: cost=0.01 -> False  spent=10
thang moi (2026-12): True  spent= 4
ttl (giay): 2764800
50 request song song, 1$ moi request -> duoc phep: 10  spent= 10
```

#### Hạn chế của `cost_guard.py` có sẵn

State nằm trong RAM (`self._records`), nên mất khi restart và không chia sẻ giữa nhiều instance. Vì vậy Part 6 lưu vào Redis. Ngoài ra, chi phí toàn hệ thống `_global_cost` không bao giờ được reset: `_global_today` được gán trong `__init__` nhưng không dùng ở đâu, nên budget "$10/ngày" thực chất cộng dồn cho tới khi restart.

**Vì sao cần cả rate limit và cost guard:** rate limit bảo vệ **tốc độ** (chống spam, quá tải, brute force), còn cost guard bảo vệ **tiền** (một request dài vẫn tốn nhiều token, nên số request ít vẫn có thể cháy ngân sách). Chỉ có một trong hai sẽ để hở phía còn lại.

---

## Part 5 — Scaling & Reliability

Môi trường: Docker trên Windows. Bản develop chạy trong container Linux `python:3.11-slim` (app là PID 1) vì Windows không gửi được SIGTERM. Bản production chạy bằng Docker Compose, project `k5-day14-scaling`, cổng 8080.

### Exercise 5.1: Health checks (`05-scaling-reliability/develop/app.py`)

Code mẫu đã có sẵn hai endpoint, tôi chạy và đọc code.

```text
$ curl -i http://localhost:8000/health
HTTP/1.1 200 OK
{"status":"ok","uptime_seconds":1.7,"version":"1.0.0","environment":"development","timestamp":"2026-11-26T09:45:28.351722+00:00","checks":{"memory":{"status":"ok","used_percent":8.8}}}

$ curl -i http://localhost:8000/ready
HTTP/1.1 200 OK
{"ready":true,"in_flight_requests":1}
```

(`in_flight_requests` bằng 1 vì middleware đếm cả chính request `/ready`.)

| | `/health` (liveness) | `/ready` (readiness) |
|---|---|---|
| Câu hỏi | Process còn sống không? | Có nhận traffic được chưa? |
| Khi fail | Platform **restart** container | Load balancer **ngừng gửi** request, không restart |
| Khi nào fail | Process treo hoặc chết | Đang khởi động, đang tắt, mất dependency (Redis) |

Bằng chứng khi tắt Redis ở bản production (gọi thẳng bên trong container `agent-1`):

```text
Redis chạy:
/health HTTP 200 {"status":"ok",...,"redis_connected":true}
/ready  HTTP 200 {"ready":true,...}

Redis tắt:
/health HTTP 200 {"status":"degraded",...,"redis_connected":false}
/ready  HTTP 503 {"detail":"Redis not available"}
```

Nếu `/health` cũng fail khi Redis chết, platform sẽ restart liên tục mọi instance, trong khi restart không sửa được Redis.

### Exercise 5.2: Graceful shutdown

Gửi một request (mock LLM trễ 3 giây), 1 giây sau gửi SIGTERM bằng `docker kill -s TERM`:

```text
$ curl -X POST "http://localhost:8000/ask?question=Long%20task"   (chạy nền)
$ docker kill -s TERM k5-day14-p5-dev                             (sau 1 giây)

{"answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."} | HTTP 200 | 3.230007s
curl exit 0
exit code: 0
```

Log của container:

```text
INFO:     172.17.0.1:38080 - "POST /ask?question=Long%20task HTTP/1.1" 200 OK
INFO:     Shutting down
INFO:     Waiting for application shutdown.
2026-11-26 09:45:32,052 INFO 🔄 Graceful shutdown initiated...
2026-11-26 09:45:32,052 INFO ✅ Shutdown complete
INFO:     Application shutdown complete.
INFO:     Finished server process [1]
2026-11-26 09:45:32,053 INFO Received signal 15 — uvicorn will handle graceful shutdown
```

Request đang chạy vẫn hoàn thành (200), sau đó process tự thoát với exit code 0.

Nhận xét:
- Việc chờ request là do **uvicorn** làm (`timeout_graceful_shutdown=30`): ngừng nhận kết nối mới, chờ request dở, rồi mới chạy phần shutdown của `lifespan`.
- `handle_sigterm` chỉ ghi log, và dòng log này xuất hiện **sau cùng** vì uvicorn bắt tín hiệu trước, tắt xong mới chuyển lại cho handler của app.
- `ask_agent` là `async def` nhưng mock LLM dùng `time.sleep`, nên theo code thì nó chặn event loop trong 3 giây. Code thật nên dùng client async hoặc `def` thường.

Tôi tự chạy lại trên PowerShell:

```text
> Start-Sleep 1; docker kill -s TERM k5-day14-p5-dev; $p.WaitForExit()
HTTP/1.1 200 OK
date: Thu, 26 Nov 2026 09:54:14 GMT
{"answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận."}
> "exit code: $(docker wait k5-day14-p5-dev)"
exit code: 0
> docker logs --tail 7 k5-day14-p5-dev
INFO:     172.17.0.1:44342 - "POST /ask?question=Long HTTP/1.1" 200 OK
INFO:     Waiting for application shutdown.
2026-11-26 09:54:17,778 INFO 🔄 Graceful shutdown initiated...
2026-11-26 09:54:17,778 INFO ✅ Shutdown complete
INFO:     Application shutdown complete.
INFO:     Finished server process [1]
2026-11-26 09:54:17,779 INFO Received signal 15 — uvicorn will handle graceful shutdown
```

### Exercise 5.3: Stateless design (`05-scaling-reliability/production/app.py`)

Anti-pattern là lưu hội thoại trong dict của process. Mỗi instance có RAM riêng, nên request sau đi vào instance khác sẽ không thấy history, và restart là mất. Bản production lưu session vào Redis (`save_session`, `load_session`, key `session:<id>`, TTL 3600 giây), nên instance nào cũng phục vụ được.

Thử anti-pattern: chạy 2 instance **không có Redis** (app tự rơi về lưu trong RAM), tạo hội thoại ở instance A rồi đọc ở instance B:

```text
chat on A: {...,"served_by":"mem-a","storage":"in-memory"}
history on A: 200
history on B: {"detail":"Session 82b479d5-9041-4a51-b718-b9c46e10fb11 not found or expired"} | HTTP 404
```

Hạn chế còn lại của code mẫu:
- Khi không kết nối được Redis lúc khởi động, app âm thầm chuyển sang RAM thay vì báo lỗi, và `/ready` vẫn trả 200. Trên production đây là lỗi khó phát hiện.
- `append_to_history` đọc rồi ghi lại cả session, nên hai request song song cùng session có thể ghi đè nhau.
- Trường `turn` bị lệch 1: request đầu tiên đã trả `turn: 2`, vì history được đọc sau khi đã thêm câu hỏi rồi còn cộng thêm 1.

### Exercise 5.4: Load balancing

```text
$ docker compose -p k5-day14-scaling up -d --build --scale agent=3
$ docker compose -p k5-day14-scaling ps
NAME                       SERVICE   STATUS                    PORTS
k5-day14-scaling-agent-1   agent     Up 16 seconds (healthy)   8000/tcp
k5-day14-scaling-agent-2   agent     Up 16 seconds (healthy)   8000/tcp
k5-day14-scaling-agent-3   agent     Up 15 seconds (healthy)   8000/tcp
k5-day14-scaling-nginx-1   nginx     Up 15 seconds             0.0.0.0:8080->80/tcp, [::]:8080->80/tcp
k5-day14-scaling-redis-1   redis     Up 26 seconds (healthy)   6379/tcp
```

10 request `POST /chat` qua Nginx:

```text
request 1  | HTTP/1.1 200 OK | instance-72f84c | redis | X-Served-By: 172.19.0.4:8000
request 2  | HTTP/1.1 200 OK | instance-ae3753 | redis | X-Served-By: 172.19.0.5:8000
request 3  | HTTP/1.1 200 OK | instance-5f502e | redis | X-Served-By: 172.19.0.3:8000
request 4  | HTTP/1.1 200 OK | instance-72f84c | redis | X-Served-By: 172.19.0.4:8000
request 5  | HTTP/1.1 200 OK | instance-ae3753 | redis | X-Served-By: 172.19.0.5:8000
request 6  | HTTP/1.1 200 OK | instance-5f502e | redis | X-Served-By: 172.19.0.3:8000
request 7  | HTTP/1.1 200 OK | instance-72f84c | redis | X-Served-By: 172.19.0.4:8000
request 8  | HTTP/1.1 200 OK | instance-ae3753 | redis | X-Served-By: 172.19.0.5:8000
request 9  | HTTP/1.1 200 OK | instance-5f502e | redis | X-Served-By: 172.19.0.3:8000
request 10 | HTTP/1.1 200 OK | instance-72f84c | redis | X-Served-By: 172.19.0.4:8000
```

Đếm dòng `POST /chat` trong `docker compose logs agent`: `agent-1` 3, `agent-2` 4, `agent-3` 3. Nginx chia round-robin đều cho 3 instance.

### Exercise 5.5: Test stateless

```text
$ python test_stateless.py
Session ID: c3fe29c5-a304-4a3f-9695-1b4689d613d7
Request 1: [instance-ae3753]
Request 2: [instance-5f502e]
Request 3: [instance-72f84c]
Request 4: [instance-ae3753]
Request 5: [instance-5f502e]
Total requests: 5
Instances used: {'instance-5f502e', 'instance-ae3753', 'instance-72f84c'}
✅ All requests served despite different instances!
--- Conversation History ---
Total messages: 10
✅ Session history preserved across all instances via Redis!
```

(Output đã bỏ phần nội dung câu hỏi và trả lời.)

Giải thích: 5 request của cùng một session đi qua 3 instance khác nhau, history vẫn đủ 10 message (5 user, 5 assistant) vì state nằm trong Redis dùng chung.

Tôi tự chạy lại stack (`up -d --build --scale agent=3`, 3 agent `healthy`) và `python test_stateless.py` trên PowerShell:

```text
Session ID: ed69fd47-5785-43e5-b1fb-08a4bf4c504c
Request 1: [instance-3aeaff]
Request 2: [instance-820b46]
Request 3: [instance-e5db99]
Request 4: [instance-3aeaff]
Request 5: [instance-820b46]
Total requests: 5
Instances used: {'instance-3aeaff', 'instance-e5db99', 'instance-820b46'}
✅ All requests served despite different instances!
--- Conversation History ---
Total messages: 10
✅ Session history preserved across all instances via Redis!
```

(Output đã bỏ phần nội dung câu hỏi và trả lời. Sau đó đã `docker compose -p k5-day14-scaling down`.)

Script không tự tắt instance, nên tôi thử thêm: tạo session, `docker stop k5-day14-scaling-agent-2`, rồi gửi tiếp 6 request cùng session.

```text
HTTP 200 | instance-ae3753 | turn 2 | session 41e6d3ce   (trước khi dừng)
HTTP 200 | instance-5f502e | turn 3 | session 41e6d3ce
HTTP 200 | instance-ae3753 | turn 4 | session 41e6d3ce
HTTP 200 | instance-5f502e | turn 5 | session 41e6d3ce
HTTP 200 | instance-ae3753 | turn 6 | session 41e6d3ce
HTTP 200 | instance-5f502e | turn 7 | session 41e6d3ce
HTTP 200 | instance-ae3753 | turn 8 | session 41e6d3ce
history "count":14
```

Cả 6 request đều 200, traffic chuyển sang 2 instance còn lại và hội thoại không mất (7 lượt = 14 message).

Quan sát thêm về Nginx: khi Redis tắt **trong lúc** `agent-2` còn đang dừng, `/ready` qua Nginx trả `502 Bad Gateway` chứ không phải 503. `proxy_next_upstream` thử lần lượt cả 3 địa chỉ, địa chỉ cuối là container đã dừng. Khi đủ 3 agent, cùng thử nghiệm trả `503 {"detail":"Redis not available"}`.

---

## Part 6 — Final Project

Output "📋 Checklist Deliverable" của `python check_production_ready.py` (phải là `PASS 12/12`):

Chạy `python check_production_ready.py` (bản đầy đủ) trong WSL2 Ubuntu, Python 3.11, có Docker:

```text
  📋 Checklist Deliverable
     ✅ Dockerfile (multi-stage, < 500 MB)
     ✅ docker-compose.yml (agent + redis)
     ✅ .dockerignore
     ✅ Health check endpoint (GET /health)
     ✅ Readiness endpoint (GET /ready)
     ✅ API Key authentication
     ✅ Rate limiting
     ✅ Cost guard
     ✅ Config từ environment variables
     ✅ Structured logging
     ✅ Graceful shutdown
     ✅ Public URL ready (Railway / Render config)
----------------------------------------------------------------
  Result: 12/12 tiêu chí đạt · 43/43 checks passed
  🎉 PASS 12/12 — PRODUCTION READY! Deploy nào!
```

Vài số đo trong lần chạy đó: image 238 MB; rate limit trả 429 sau 5 request (`RATE_LIMIT_PER_MINUTE=5`); `docker stop` exit code 0 trong 0.9s.

Tôi tự chạy lại script chấm đầy đủ trong WSL2: `PASS 12/12`, 43/43 checks, image 238 MB, `docker stop` exit code 0 trong 0.8s.

Tôi cũng tự gọi agent chạy bằng `docker compose -p k5-day14-final up -d --build` (`AGENT_API_KEY=dev-key` là key thử trên máy):

```text
$ curl -i localhost:8000/ready
HTTP/1.1 200 OK
$ curl -i -X POST localhost:8000/ask -H 'Content-Type: application/json' -d '{"question":"Hello"}'
HTTP/1.1 401 Unauthorized
$ curl -i -X POST localhost:8000/ask -H 'X-API-Key: dev-key' -H 'Content-Type: application/json' -d '{"question":"Hello"}'
HTTP/1.1 200 OK
```

---

## AI log

Mỗi lần dùng AI cho code Part 6 hoặc câu trả lời, ghi: hỏi gì, nhận gì, tự sửa và tự kiểm tra thế nào.

| # | Hỏi gì | Nhận được gì | Tự sửa / tự kiểm tra |
|---|---|---|---|
| 1 | Hướng dẫn Part 1, 2 và điền `MISSION_ANSWERS.md` (Claude Code) | Phân tích anti-pattern, câu trả lời Dockerfile, bảng so sánh; output lệnh Part 1, 2 do tôi chạy và gửi lại | Tôi tự chạy lệnh Part 1, 2. Lệnh JSON trên PowerShell trả 500 do mất dấu nháy, sau đó gửi body qua file thì 200 |
| 2 | Chạy và hoàn thiện Part 4 (Claude Code) | AI chạy các lệnh Part 4 trên máy tôi, viết câu trả lời và hàm `check_budget` dùng Redis, test trên Redis tạm | Tôi đối chiếu với `CODE_LAB.md` (dòng 3) và tự chạy lại vòng lặp 20 request trên PowerShell: 10 lần 200, 10 lần 429 |
| 3 | Yêu cầu review lại Part 4 theo CP3 | AI chạy lại 20 request, dán `curl -i`, bổ sung implement cost guard | Tôi phát hiện bản đầu chỉ chạy 15 request, trong khi `CODE_LAB.md` yêu cầu 20 |
| 4 | Chạy và hoàn thiện Part 5 (Claude Code) | AI chạy các bài 5.1–5.5 trên máy tôi (kèm thử dừng instance, tắt Redis, lưu state trong RAM) và viết câu trả lời | Tôi tự chạy lại stack 3 instance với `test_stateless.py` (3 instance, 10 message) và bài SIGTERM (200, exit code 0) |
| 5 | Làm Part 6 (Claude Code) | AI viết code trong `06-lab-complete/` (app, Dockerfile, compose, file deploy), chạy script chấm trong WSL2 (PASS 12/12) và test thêm xử lý lỗi qua `docker compose` | Tôi tự chạy script chấm (PASS 12/12) và gọi agent qua `docker compose`: `/ready` 200, `/ask` không key 401, có key 200 |
| 6 | Deploy Railway và viết Part 3 (Claude Code) | AI hướng dẫn lệnh Railway, chỉ ra lỗi build nhầm thư mục, viết `DEPLOYMENT.md` và mục Part 3 | Tôi tự đăng nhập, tạo service, đặt biến, deploy và chạy 4 lệnh tự kiểm: 200, 200, 401, 200 |
| 7 | Hoàn thiện CP7 (Claude Code) | AI thêm metric, chạy load test và eval trong WSL, bổ sung `KNOWLEDGE_BASE`, viết `BENCHMARK_REPORT.md` mục 1–3 và job CI | Tôi yêu cầu đối chiếu lại RULES mục "Không được sửa": script chấm và `golden_dataset.jsonl` không đổi, chỉ thêm vào `KNOWLEDGE_BASE`. Tôi cũng tự chạy lại phần đo của CP7, kết quả giống bản AI chạy |
| 8 | Thực hiện CP8 (Claude Code) | AI bật stack, sửa Dockerfile của agent observability, tạo tải, tạo lỗi cho alert firing, chạy benchmark scale và viết mục 4–6 của `BENCHMARK_REPORT.md` | Tôi tự chụp 4 ảnh Grafana, Jaeger (2 trace) và Prometheus Alerts theo hướng dẫn. Tôi cũng tự chạy lại phần đo của CP8, kết quả giống bản AI chạy |
| 9 | Rà soát theo RULES, SUBMISSION, RUBRIC (Claude Code) | AI phát hiện và sửa p99 sai ở bảng scale, đo phụ đợt 2, sửa lại kết luận mục 2.1, lưu file bằng chứng vào `06-lab-complete/benchmark-observability/extra-evidence/`, đổi trường `dataset` trong `eval_*.json` sang đường dẫn tương đối (không đổi số đo) | Tôi yêu cầu rà soát và duyệt đề xuất cập nhật |

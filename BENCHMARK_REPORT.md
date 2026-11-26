# Benchmark & Observability Report — Day 14

> Mọi con số phải lấy từ report JSON / CSV / screenshot thật, không ước lượng.

**Họ tên:** VuNamKhanh  
**Ngày chạy:** 2026-11-26  
**Môi trường:** AMD Ryzen 7 5825U, Windows 11 + WSL2 Ubuntu (16 CPU luồng, 11 GB RAM), Python 3.11. Phần develop chạy trực tiếp, không qua Docker.

---

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
|---|---|---|
| p95 latency `/ask` | < 500 ms | Baseline p95 khoảng 220 ms ở tải thấp, 500 ms còn dư địa gấp hơn 2 lần cho tải tăng |
| Error rate `/ask` | < 2 % | Mock LLM lỗi khoảng 1% (`MOCK_ERROR_RATE`), nên 2% chỉ báo động khi có vấn đề thật |
| Accuracy trên golden dataset | ≥ 95 % | Với 23 câu, chỉ cho phép sai tối đa 1 câu |

---

## 2. Benchmark hiệu năng (develop, `load_test.py`)

### 2.1 Concurrency vs latency (agent v2)

300 request mỗi mức. Số lấy từ `reports/load_v2_c*.json`.

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO |
|---|---|---|---|---|---|---|
| 1 | 3.87 | 190.8 | 224.0 | 1702.7 | 1.0% | PASS |
| 10 | 36.09 | 187.5 | 220.3 | 1686.4 | 1.0% | PASS |
| 50 | 102.51 | 202.7 | 550.0 | 1711.5 | 1.0% | FAIL (p95) |
| 100 | 48.63 | 535.8 | 3898.5 | 4222.4 | 1.0% | FAIL (p95) |

**Nhận xét:** RPS không tăng tuyến tính.

- Từ 1 lên 10, RPS tăng 9,3 lần (gần tuyến tính) và p95 gần như không đổi, vì agent async và phần lớn thời gian là chờ LLM.
- Từ 10 lên 50, concurrency gấp 5 nhưng RPS chỉ gấp 2,8. Với 300 request, mỗi mức chạy rất ngắn nên vài request chậm khoảng 1,7 giây kéo dài tổng thời gian.
- Ở 100, RPS **giảm** còn 48,63 và p95 lên 3,9 giây. Tôi đo phụ hai đợt để tìm nguyên nhân (file trong [`06-lab-complete/benchmark-observability/extra-evidence/`](06-lab-complete/benchmark-observability/extra-evidence/), mỗi loại 2 lần):

| Đợt | Phép đo phụ | RPS | p95 client (ms) | p95 server (ms) |
|---|---|---|---|---|
| 1 | 1 client, c=50 | 103.9 / 126.7 | 252.7 / 249.7 | 216.9 / 215.5 |
| 1 | 1 client, c=100 | 53.5 / 62.3 | 3548.1 / 3846.0 | 234.7 / 233.2 |
| 1 | 2 client × c=50 (600 request) | mỗi client 142.5–161.1 | 257.0–260.7 | không đo |
| 2 | 1 client, c=50 | 55.5 / 66.5 | 2260.6 / 1743.1 | 226.3 / 1665.7 |
| 2 | 1 client, c=100 | 49.7 / 45.6 | 5372.0 / 5073.9 | 258.5 / 263.1 |
| 2 | 2 client × c=50 (600 request) | mỗi client 66.8–102.4 | 1645.5–2528.4 | không đo |

- **Điều lặp lại được:** ở c=100, cả 4 lần đo, thời gian xử lý trong agent (log `http_request`) có p95 233–263 ms trong khi client thấy 3,5–5,4 giây. Phần lớn thời gian chờ nằm ngoài đoạn agent đo được. Lưu ý log chỉ tính từ lúc request vào middleware, không tính thời gian xếp hàng trước đó.
- **Điều không lặp lại được:** đợt 1 gợi ý nút thắt là `load_test.py` chạy một tiến trình (chia 2 client thì p95 về khoảng 260 ms). Đợt 2 không tái hiện: c=50 cũng chậm và chia 2 client không cải thiện. Vì vậy tôi **chưa xác định được nguyên nhân**. Đợt 2 chạy khi laptop dùng pin (power plan Balanced); tôi không ghi trạng thái nguồn của đợt 1.
- p95 ở c=50 là 550 ms trong file nộp, 250 ms ở đợt 1 và 1,7–2,3 giây ở đợt 2. Với 300 request trên một laptop, kết quả ở concurrency cao dao động quá lớn để kết luận từ một lần chạy.

### 2.2 Tail latency

Concurrency 20, 300 request. Số lấy từ `reports/load_v2_slow_*.json`.

| `MOCK_SLOW_RATE` | avg (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|
| 0 | 189.7 | 218.1 | 232.7 |
| 0.03 (mặc định) | 248.4 | 302.5 | 1704.8 |
| 0.1 | 356.6 | 1692.3 | 1729.5 |

**Nhận xét:** p99 nhạy nhất: chỉ 3% request chậm đã làm p99 tăng 7,3 lần (232,7 → 1704,8 ms), trong khi avg chỉ tăng 31%. p95 chỉ nhảy vọt khi tỉ lệ chậm vượt 5% (ở mức 0.1 tăng 7,8 lần), lúc đó avg mới tăng 88%. SLO không nên đặt theo average vì average trộn request nhanh và chậm: ở mức 0.1, avg 356,6 ms vẫn "đạt" ngưỡng 500 ms trong khi hơn 5% người dùng chờ khoảng 1,7 giây.

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`)

| Chỉ số | Agent v1 | Agent v2 | Agent v2 (sau khi sửa KB) |
|---|---|---|---|
| Accuracy | 4.3% (1/23) | 91.3% (21/23) | 100% (23/23) |
| Avg tokens / câu | 57.1 | 109.3 | 114.8 |
| Tổng cost (USD) | 0.000405 | 0.000764 | 0.000801 |
| Cost / câu đúng (USD) | 0.00040455 | 0.00003639 | 0.00003481 |
| Quality gate | FAIL | PASS | PASS (min 100%, không regression) |

**Những câu v2 trả lời sai ban đầu và cách bạn sửa:**

| ID | Keyword bị thiếu | Bạn đã sửa gì |
|---|---|---|
| `scaling-03` | `cpu`, `memory`, `custom metrics` | Thêm tài liệu về Kubernetes HPA vào `KNOWLEDGE_BASE` |
| `security-02` | `token`, `hết hạn`, `chữ ký` | Thêm tài liệu so sánh API key và JWT vào `KNOWLEDGE_BASE` |

Chỉ sửa `utils/mock_llm.py` của bản develop, không sửa `golden_dataset.jsonl`.

**Nhận xét về trade-off chất lượng / chi phí / latency giữa v1 và v2:** v2 dùng gần gấp đôi token mỗi câu (109,3 so với 57,1) và tổng cost gấp 1,9 lần, nhưng accuracy tăng từ 4,3% lên 91,3%. Tính theo **cost / câu đúng**, v2 rẻ hơn khoảng 11 lần. "Cost / câu" sẽ kết luận ngược lại là v1 rẻ hơn, vì nó không tính câu trả lời sai là tiền bỏ đi. Về latency, p95 trong eval là 190,3 ms (v1) và 224,1 ms (v2). p95 1532,5 ms ở lần eval cuối là do 2 trong 23 request rơi vào nhóm chậm ngẫu nhiên, không phải do tài liệu mới; 23 mẫu là quá ít để kết luận về latency.

**Quality gate trong CI:** chạy eval cho v1 với `--baseline reports/eval_v2.json` cho **exit code 1** (accuracy 4,3%, 20 câu regression). `run_eval.py` trả exit 1 khi accuracy dưới `--min-accuracy` hoặc có regression, nên bước CI fail và PR không merge được (khi bật branch protection yêu cầu check này). Job nằm ở [`.github/workflows/eval.yml`](.github/workflows/eval.yml).

---

## 4. Observability stack (production)

Số đo từ Prometheus và `docker stats` ở mục 4 và 5 được ghi lại trong [`06-lab-complete/benchmark-observability/extra-evidence/cp8_so_do_ghi_lai.txt`](06-lab-complete/benchmark-observability/extra-evidence/cp8_so_do_ghi_lai.txt).

Stack chạy bằng `docker compose -p k5-day14-observability up -d --build`, 2 agent (mỗi agent giới hạn 0.5 CPU, 256 MB), Locust headless 30 user làm tải nền.

Lưu ý: ở lần chạy đầu, agent restart liên tục với `ModuleNotFoundError: No module named 'uvicorn'`. User `agent` có home là `/app` nhưng package được copy vào `/home/agent/.local`. Tôi sửa `production/Dockerfile` bằng một dòng `ENV PYTHONUSERBASE=/home/agent/.local`.

Unit test alert rules (`promtool test rules`): `SUCCESS`.

### 4.1 Screenshot

- [x] Dashboard Grafana khi đang có tải: [grafana-dashboard.png](screenshots/grafana-dashboard.png)
- [x] Trace chậm trong Jaeger: [jaeger-slow-trace.png](screenshots/jaeger-slow-trace.png)
- [x] Trace lỗi trong Jaeger, có event `exception`: [jaeger-error-trace.png](screenshots/jaeger-error-trace.png)
- [x] Trang Alerts của Prometheus, 2 alert đang **firing**: [prometheus-alert-firing.png](screenshots/prometheus-alert-firing.png)

**Trả lời Exercise 7.4** (đo lúc 17:59, 30 user):

1. avg = 228 ms, p50 = 176 ms, p95 = 294 ms, p99 = 1798 ms. p95 chỉ cao hơn avg một ít, còn p99 cao gấp gần 8 lần avg: có một nhóm nhỏ request rất chậm (khoảng 3%, `MOCK_SLOW_RATE`) mà avg che mất.
2. Có. Nginx chia đều: 9,55 và 9,53 req/s cho 2 instance (tổng 19,1 req/s).
3. Input 1379 tokens/s, output 731 tokens/s. Input gồm system prompt, tài liệu retrieval và câu hỏi, còn output chỉ là câu trả lời.
4. `curl http://localhost:8080/metrics` trả **404**. Nginx chặn `/metrics` để không lộ thông tin hệ thống ra ngoài; Prometheus scrape thẳng từng agent trong mạng nội bộ.

### 4.2 Thí nghiệm "phá hệ thống"

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
|---|---|---|---|---|
| A | `MOCK_ERROR_RATE=0.2` | `AgentHighErrorRate` | 99 giây (pending ở giây 39) | Error rate |
| B | `MOCK_SLOW_RATE=0.3` | `AgentHighLatencyP95` | 154 giây (pending ở giây 34) | Latency p95/p99 |
| C | `LLM_MODEL=mock-llm-large` | Không thực hiện | Không đo được | Cost burn rate |
| D | `docker pause` 1 instance | Không thực hiện | | |
| E | `AGENT_VERSION=v1` | Không thực hiện | | |

A và B được áp dụng **cùng lúc** để hai alert cùng firing trong một ảnh; cả hai thời gian tính từ cùng một thời điểm đổi.

Số đo trước và trong khi lỗi:

| Chỉ số | Trước | Sau khi đổi A + B |
|---|---|---|
| Error rate | 0,95% | 21,5% |
| p50 | 176 ms | 198 ms |
| avg | 228 ms | 586 ms |
| p95 | 294 ms | 1898 ms |
| Traffic | 19,1 req/s | 15,4 req/s |

**Phân tích:**
- p50 gần như không đổi trong khi p95 tăng hơn 6 lần, nên alert latency phải đặt theo p95.
- Thời gian tới firing gồm thời gian để cửa sổ `rate(...[1m])` vượt ngưỡng (34–39 giây) cộng thời gian `for` của rule (1 phút cho lỗi, 2 phút cho latency).
- Không làm thí nghiệm C vì `LLMCostBurnRateHigh` **đã firing ngay ở cấu hình mặc định**: 30 user tạo chi phí khoảng $2,3/giờ, trên ngưỡng $2. Ngưỡng này cần hiệu chỉnh theo tải thực, nếu không sẽ gây alert fatigue.

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?**

Chất lượng giảm không làm lỗi hay latency xấu đi (v1 còn nhanh và rẻ hơn), nên metric hạ tầng vẫn xanh. Cần: chạy eval trên golden dataset trước khi deploy và chặn bằng quality gate (đã đo: v1 đạt 4,3%, gate fail với exit code 1); chạy eval định kỳ trên bản đang chạy; thu thập phản hồi người dùng; và đặt alert cho tín hiệu gián tiếp như retrieval hit ratio hoặc phiên bản agent đang chạy.

### 4.3 Debug bằng trace

Trace chậm nhất tìm được:

- `trace_id`: `a0fccb372440d6fed1da3b97ef1bf095`
- Tổng thời gian: 2237,7 ms
- Span chiếm nhiều thời gian nhất: `chat mock-llm-small` (2132,0 ms, 95%); `agent.retrieve_context` chỉ 21,4 ms
- Dòng log tương ứng (cùng `trace_id`):

```json
{"ts": "2026-11-26T10:58:08.206841+00:00", "level": "INFO", "service": "observable-agent", "instance": "7ff6cc5b661d", "event": "llm_call", "trace_id": "a0fccb372440d6fed1da3b97ef1bf095", "span_id": "8dc9aecec2c8f6ca", "request_id": "ebd9e14980e1", "model": "mock-llm-small", "agent_version": "v2", "input_tokens": 76, "output_tokens": 39, "cost_usd": 3.5e-05, "llm_ms": 1670.2}
{"ts": "2026-11-26T10:58:08.210369+00:00", "level": "INFO", "service": "observable-agent", "instance": "7ff6cc5b661d", "event": "http_request", "trace_id": "a0fccb372440d6fed1da3b97ef1bf095", "span_id": "8dc9aecec2c8f6ca", "request_id": "ebd9e14980e1", "method": "POST", "route": "/ask", "status": 200, "ms": 2159.5}
```

Chậm là do bước gọi LLM, không phải retrieval hay code của agent. `llm_ms` = 1670 là độ trễ mock định tạo ra, còn span đo được 2132 ms. Phần chênh khoảng 460 ms có thể do container bị giới hạn CPU (tôi chưa kiểm chứng).

Trace lỗi: `6cc4bedee1898a40069fd8c2a5453519`, tổng 119,9 ms, span `chat mock-llm-small` (95,5 ms) có event `exception`.

```json
{"ts": "2026-11-26T11:00:24.996002+00:00", "level": "INFO", "service": "observable-agent", "instance": "f8dc6a62685e", "event": "llm_error", "trace_id": "6cc4bedee1898a40069fd8c2a5453519", "span_id": "193d6029cf5f2a03", "request_id": "9c1291d20008", "error": "Upstream LLM error: 503 Service Unavailable (mock)"}
```

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

Dòng `/ask` trong `benchmark-results/scale_1_stats.csv` và `scale_3_stats.csv`:

| Số instance | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
|---|---|---|---|---|---|
| 1 | 55.58 | 220 | 1200 | 1800 | 58 / 6620 (0.88%) |
| 3 | 59.08 | 200 | 290 | 1700 | 90 / 7039 (1.28%) |

Lệnh Locust phải thêm `--no-deps`:

```bash
docker compose -p k5-day14-observability up -d --scale agent=3
docker compose -p k5-day14-observability run --rm --no-deps locust -f /mnt/locust/locustfile.py \
  --host http://nginx --headless -u 100 -r 10 -t 2m --csv /mnt/results/scale_3
```

Không có `--no-deps`, `compose run` khởi động lại các service phụ thuộc và đưa agent về `replicas: 2`. Lần chạy đầu của tôi gặp đúng lỗi này (cả hai lượt đều chạy 2 instance) nên đã bỏ và chạy lại. Ở lần chạy lại, số container là 1 và 3 trong suốt lúc đo.

**Giải thích kết quả:** Có, scale từ 1 lên 3 giảm p95 từ 1200 ms xuống 290 ms (khoảng 4 lần).

- Với 1 instance, một lần đo `docker stats` cho agent dùng 39,6% CPU trong khi giới hạn là 0,5 CPU (50%), tức gần chạm trần, nên request phải xếp hàng. Với 3 instance mỗi cái chỉ khoảng 19%.
- LLM p95 giống nhau ở cả hai (khoảng 198 ms), nên phần cải thiện đến từ phía agent, không phải LLM.
- p99 gần như không đổi (1800 → 1700 ms): đó là tail latency do LLM (mock thêm 1,5 giây cho khoảng 3% request), thêm instance không giải quyết được.
- RPS chỉ tăng nhẹ (55,6 → 59,1) vì Locust mô phỏng 100 user có thời gian nghỉ 0,5–2 giây, tải đầu vào gần như cố định.
- Tỉ lệ lỗi quanh 1% ở cả hai là do `MOCK_ERROR_RATE=0.01`.

---

## 6. Kết luận

- 3 điều học được về benchmark & observability:
  1. Phải đọc percentile: avg và p50 có thể đẹp trong khi p95/p99 xấu (thí nghiệm A+B: p50 176 → 198 ms, p95 294 → 1898 ms).
  2. Phải kiểm tra chính phép đo: ở c=100 client thấy p95 vài giây trong khi agent xử lý khoảng 250 ms; kết quả ở concurrency cao không lặp lại được giữa hai đợt; lệnh scale thiếu `--no-deps` âm thầm đo sai số instance.
  3. Metrics cho biết có vấn đề, trace cho biết ở bước nào, log cho biết lỗi gì; `trace_id` nối ba thứ lại. Lỗi chất lượng thì cả ba không tự phát hiện, cần eval.
- Nếu đưa agent này lên production thật, tôi sẽ thêm:
  - Metric và alert ở tầng Nginx (5xx, 504, latency) hoặc synthetic check từ bên ngoài, vì lỗi ở load balancer không hiện trong metric của agent.
  - Alert cho chất lượng: eval định kỳ, retrieval hit ratio tụt, tỉ lệ phản hồi xấu của người dùng.
  - Alert cost theo ngân sách ngày và hiệu chỉnh ngưỡng $/giờ theo tải thực.
  - Alert CPU/memory (saturation) để biết khi nào cần scale trước khi p95 xấu.

---

## Phụ lục — Exercise 7.1: metrics của agent

Một ví dụ cho mỗi loại, lấy từ `curl localhost:8002/metrics`:

```text
Counter   : http_requests_total{method="POST",route="/ask",status="200"} 1.0
Gauge     : agent_in_flight_requests 0.0
Histogram : http_request_duration_seconds_bucket{le="0.2",method="POST",route="/ask"} 1.0
```

**Vì sao label `route` dùng `route.path`:** nếu dùng `request.url.path`, mỗi URL lạ mà bot quét (`/wp-admin`, `/.env`, ...) tạo một time series mới, cardinality bùng nổ và Prometheus tốn RAM. Gọi thử 3 URL lạ, cả 3 gộp vào một series:

```text
http_requests_total{method="GET",route="unmatched",status="404"} 3.0
```

**Metric mới `agent_question_length_chars`** (Histogram, thêm trong `develop/app.py`):

```text
agent_question_length_chars_bucket{le="20.0"} 0.0
agent_question_length_chars_bucket{le="50.0"} 1.0
agent_question_length_chars_count 1.0
agent_question_length_chars_sum 40.0
```

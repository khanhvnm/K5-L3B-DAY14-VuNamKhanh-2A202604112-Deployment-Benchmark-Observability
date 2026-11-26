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
- Ở 100, RPS **giảm** còn 48,63. Tôi đo lại để tìm nguyên nhân (các lần đo phụ này không lưu vào `reports/`):

| Phép đo phụ (2 lần mỗi loại) | RPS | p95 client (ms) | p95 server (ms) |
|---|---|---|---|
| 1 client, c=50 | 103.9 / 126.7 | 252.7 / 249.7 | 216.9 / 215.5 |
| 1 client, c=100 | 53.5 / 62.3 | 3548.1 / 3846.0 | 234.7 / 233.2 |
| 2 client, mỗi client c=50 (600 request) | mỗi client 142–161 | 257–261 | không đo |

Ở c=100, thời gian xử lý trong agent (log `http_request`) vẫn p95 khoảng 235 ms. Cùng 100 kết nối nhưng chia cho 2 tiến trình tạo tải thì p95 về khoảng 260 ms. Vậy nút thắt ở c=100 là **`load_test.py` chạy một tiến trình**, không phải agent. Bài học: phải kiểm tra công cụ tạo tải trước khi kết luận về hệ thống.

p95 ở c=50 trong file nộp là 550 ms (FAIL), hai lần đo lại chỉ khoảng 250 ms. Với 300 request, p95 nằm sát ranh giới của nhóm request chậm nên dao động mạnh giữa các lần chạy.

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

### 4.1 Screenshot

- [ ] Dashboard Grafana khi đang có tải (thấy rõ Golden Signals)
- [ ] Một trace chậm trong Jaeger (thấy span nào chiếm thời gian)
- [ ] Một trace lỗi trong Jaeger (có event `exception`)
- [ ] Trang Alerts của Prometheus với ít nhất 1 alert đang **firing**

### 4.2 Thí nghiệm "phá hệ thống"

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
|---|---|---|---|---|
| A | `MOCK_ERROR_RATE=0.2` | | | |
| B | `MOCK_SLOW_RATE=0.3` | | | |
| C | `LLM_MODEL=mock-llm-large` | | | |
| D | `docker pause` 1 instance | | | |
| E | `AGENT_VERSION=v1` | | | |

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?**

...

### 4.3 Debug bằng trace

Chọn 1 trace chậm nhất bạn tìm được:

- `trace_id`: ...
- Tổng thời gian: ... ms
- Span chiếm nhiều thời gian nhất: ... (... ms, ...%)
- Dòng log tương ứng (grep theo `trace_id`):

```json

```

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

| Số instance | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
|---|---|---|---|---|---|
| 1 | | | | | |
| 3 | | | | | |

**Giải thích kết quả:** Scale có cải thiện p95 không? Nút thắt nằm ở đâu?

...

---

## 6. Kết luận

- 3 điều bạn học được về benchmark & observability:
  1. ...
  2. ...
  3. ...
- Nếu đưa agent này lên production thật, bạn sẽ thêm metric / alert nào nữa?

...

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

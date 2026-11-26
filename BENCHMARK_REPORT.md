# Benchmark & Observability Report — Day 14

**Họ tên:** Nguyễn Minh Nhân · MSSV 2A202603723

**Ngày chạy:** 26/11/2026 (Asia/Saigon)

**Môi trường:** Windows 11, Docker Desktop 4.99.0 (Engine 29.9.3), Python 3.11.18 Linux (`/opt/lab-venv`, `os.name=posix`) trên WSL2. Docker: 12 vCPU, 15.50 GiB RAM; mỗi agent production: 0.5 CPU / 256 MiB.

Bài lab dùng mock LLM. Chi phí tính từ token ước lượng và đơn giá mô phỏng, không phải hóa đơn Railway hay hiệu năng LLM thật.

## 1. SLO của agent

| SLI | SLO | Lý do |
|---|---|---|
| p95 `/ask` develop | ≤ 500 ms | Ngưỡng mặc định của script, giữ nguyên xuyên suốt |
| Error rate develop | ≤ 2% | Ngưỡng mặc định; lỗi upstream mock vẫn được tính là lỗi |
| Accuracy quality gate CI | ≥ 85%, không regression | Gate tự động trước merge |
| Accuracy sau sửa KB | 100% (23/23) | Mục tiêu CP7, không thay dataset/pass-threshold |

Alert production: error >5% trong 1 phút, p95 >1 giây trong 2 phút, instance down 30 giây, cost burn >2 USD/giờ trong 2 phút. Giữ nguyên ngưỡng và thời gian `for`.

## 2. Benchmark hiệu năng (develop, load_test.py)

Mỗi lượt 300 request, 6 câu cố định, v2 port 8002, mock-llm-small (latency 120 ms, jitter 60 ms, retrieval 20 ms, error rate 0.01). Các lượt slow rate dùng concurrency 20. Bỏ warm-up; percentile tính trên HTTP 200, error rate tính trên mọi request. Mỗi cấu hình đo một lượt.

### 2.1 Concurrency vs latency (v2 trước sửa KB)

| Concurrency | Total / 200 | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO |
|---|---|---|---|---|---|---|---|
| 1 | 300 / 300 | 3.95 | 193.3 | 224.7 | 1696.6 | 0.00% | PASS |
| 10 | 300 / 296 | 35.67 | 196.5 | 226.1 | 1707.7 | 1.33% | PASS |
| 50 | 300 / 297 | 100.78 | 229.8 | 385.2 | 1710.3 | 1.00% | PASS |
| 100 | 300 / 297 | 46.04 | 1000.0 | 4922.5 | 5294.8 | 1.00% | FAIL |

Bằng chứng: `reports/load_v2_c1.json`, `load_v2_c10.json`, `load_v2_c50.json`, `load_v2_c100.json`; [command/output thật](evidence/benchmark-baseline.txt).

Ở concurrency 100, RPS giảm và p95 đạt **4922.5 ms**, vượt SLO 500 ms (exit 1). Có thể do queueing, scheduling và tài nguyên host dùng chung với Docker build/stack khác. Chưa có CPU profile hoặc lượt đo lặp để xác định bottleneck.

### 2.2 Tail latency

| MOCK_SLOW_RATE | avg (ms) | p95 (ms) | p99 (ms) | RPS | Error rate | SLO |
|---|---|---|---|---|---|---|
| 0 | 200.9 | 240.9 | 265.6 | 97.62 | 1.67% | PASS |
| 0.03 | 243.7 | 263.3 | 1703.7 | 63.14 | 0.67% | PASS |
| 0.1 | 339.9 | 1682.0 | 1713.2 | 49.83 | 1.00% | FAIL |

Kết quả: `reports/load_v2_slow_0.json`, `load_v2_slow_0.03.json`, `load_v2_slow_0.1.json` (script gốc, `--out`). Slow rate 0.03 làm p99 tăng từ 265.6 lên 1703.7 ms, nhưng avg chỉ tăng từ 200.9 lên 243.7 ms. Ở slow rate 0.1, p95 tăng lên 1682.0 ms. Percentile phản ánh tail latency tốt hơn average.

## 3. Benchmark chất lượng (eval/run_eval.py)

Dataset gốc gồm 23 câu, keyword threshold 0.6. Eval v1/v2 dùng MOCK_ERROR_RATE=0, slow rate 0.03. Đo v2 trước khi sửa KB và restart sau khi sửa. SHA256 dataset và mock được lưu trong `evidence/benchmark-*-environment.json`.

| Chỉ số | Agent v1 | Agent v2 | V2 sau sửa KB |
|---|---|---|---|
| Accuracy | 1/23 (4.35%) | 21/23 (91.30%) | 23/23 (100.00%) |
| Avg tokens/câu | 57.3 | 109.3 | 113.7 |
| Tổng cost USD (mô phỏng) | 0.000406 | 0.000764 | 0.000790 |
| Cost/câu đúng USD | 0.00040635 | 0.00003639 | 0.00003436 |
| Latency p95 ms | 185.2 | 219.4 | 1714.3 |
| HTTP errors | 0 | 0 | 0 |
| Quality gate | FAIL | PASS | PASS |

Gate v1: min-accuracy 0.8; v2: 0.8 + baseline v1; fixed v2: 1.0 + baseline v2. Dataset và keyword threshold giữ nguyên.

| ID | Keyword thiếu ban đầu | Sửa implementation |
|---|---|---|
| security-02 | token, hết hạn, chữ ký | Thêm tài liệu JWT so với API key |
| scaling-03 | cpu, memory, custom metrics | Thêm tài liệu HPA/CPU/memory/custom metrics |

Thêm hai entry JWT/HPA vào KNOWLEDGE_BASE trước entry tổng quát để tránh tie keyword match; đồng bộ sang `production/utils/mock_llm.py`. Không đổi thuật toán eval.

V2 fixed đạt 100%, **0 regression**, tăng 95.65 điểm % so với v1. Retrieval tăng token nhưng giảm cost/câu đúng. Kết quả keyword eval nhỏ không đại diện chất lượng LLM thật.

P95 fixed v2 là 1714.3 ms so với 219.4 ms trước sửa; 3/23 câu vượt 1 giây (baseline: 0). Slow rate vẫn 0.03. Cần lặp đo, kiểm soát RNG và host trước khi kết luận KB gây regression latency. Quality gate chỉ kiểm accuracy/regression câu trả lời.

[Workflow CI](.github/workflows/eval.yml) khởi động agent, chờ /health, chạy eval với `--min-accuracy 0.85 --baseline reports/eval_v2.json`; exit 1 làm job fail. Đã kiểm tra local, chưa xác minh CI remote. Cần required status check/branch protection để chặn merge.

## 4. Observability stack (production)

### 4.1 Screenshot và Exercise 7.1/7.4

\- [x] [Grafana dashboard có tải](screenshots/grafana-dashboard.png)

\- [x] [Trace chậm thật](screenshots/jaeger-slow-trace.png)

\- [x] [Trace lỗi thật](screenshots/jaeger-error-trace.png), raw span có exception event

\- [x] [Prometheus Alerts có ít nhất hai alert đồng thời firing](screenshots/prometheus-alert-firing.png)

Snapshot PromQL tại [observability-queries.json](evidence/observability-queries.json): p95 **295.77 ms**, avg **235.71 ms**, error rate **1.01%**. Snapshot và screenshot được lấy gần nhau, dùng cửa sổ rate 1 phút nên không bắt buộc bằng số aggregate toàn lượt Locust.

| Instance (Docker IP tại lúc scrape) | RPS /ask |
|---|---|
| 172.20.0.4:8000 | 20.44 |
| 172.20.0.8:8000 | 20.38 |
| 172.20.0.9:8000 | 20.51 |

Traffic phân bố khá đều qua 3 instance. Input tokens/s 4689.78 > output tokens/s 2445.29 do system prompt và retrieval context. Nginx trả **404** cho /metrics; Prometheus scrape trực tiếp từng agent. [HTTP](evidence/nginx-metrics-blocked.txt), [metrics](evidence/production-metrics.txt), [targets](evidence/prometheus-targets.json).

Exercise 7.1: Counter `http_requests_total`/`llm_tokens_total`, Gauge `agent_in_flight_requests`, Histogram `http_request_duration_seconds`. Thêm histogram `agent_question_length_chars` vào develop. Dùng route template/unmatched, tránh label theo độ dài, user_id hoặc request_id để hạn chế cardinality.

Windows dành riêng dải 4304–4403 nên đặt `OTLP_HOST_PORT=14318` trong `.env`. Nội bộ vẫn dùng `http://jaeger:4318`, `agent:8000/metrics` và `prometheus:9090`. [Bằng chứng routing và health](evidence/otlp-routing.json); trace xác nhận exporter hoạt động.

### 4.2 Thí nghiệm phá hệ thống

| Thí nghiệm | Cấu hình | Alert firing | Từ lúc bắt đầu thay cấu hình đến lần quan sát firing |
|---|---|---|---|
| A | MOCK_ERROR_RATE=0.2 | AgentHighErrorRate | 90.08 giây |
| B | MOCK_SLOW_RATE=0.3 | AgentHighLatencyP95 | 145.30 giây |
| C | Model large | Chưa thực hiện riêng | Không có số đo |
| D | Pause một instance | Chưa thực hiện | Không có số đo |
| E | v1 không retrieval | Phân tích từ code, không chạy chaos riêng | Không có số đo |

A/B chạy đồng thời (30 users, ramp 5, 4 phút), không phải hai thí nghiệm độc lập. Polling 5 giây; thời gian firing gồm recreate, scrape và evaluate. LLMCostBurnRateHigh chịu ảnh hưởng tải trước nên không dùng để đo phản ứng A/B. [Alert](evidence/alert-observations.json), [mốc bắt đầu](evidence/chaos-start.json), [Locust chaos](evidence/locust-chaos.txt).

E có thể giảm quality dù latency/error tốt: cần golden dataset, eval semantic/nghiệp vụ và feedback. Lỗi 504 tại Nginx có thể không được app ghi nhận; cần metric/synthetic check ở gateway. `for:0s` dễ nhiễu, `for:30m` có thể bỏ sót sự cố ngắn.

### 4.3 Debug bằng trace

Trace llm_call chậm nhất trong lượt thu bằng chứng:

\- trace_id: `9b85f5f0a1e691721a3a67b622026a8f`

\- Tổng thời gian: **1705.812 ms**

\- Span chính: **chat mock-llm-small**, **1687.774 ms**, **98.94%** tổng trace

\- [Raw trace OTLP JSON](evidence/jaeger-slow-trace.json)

```json

{"ts": "2026-11-26T12:02:11.737099+00:00", "level": "INFO", "service": "observable-agent", "instance": "0f39af227982", "event": "llm_call", "trace_id": "9b85f5f0a1e691721a3a67b622026a8f", "span_id": "2a17a4d4b39692bd", "request_id": "16351b536628", "model": "mock-llm-small", "agent_version": "v2", "input_tokens": 72, "output_tokens": 40, "cost_usd": 3.5e-05, "llm_ms": 1688.4}

```

Trace lỗi: `29c5d6c850863ad4e9867a72c1b336b1`, tổng 850.343 ms; span LLM status ERROR, event exception trong [raw trace](evidence/jaeger-error-trace.json). Log cùng trace_id:

```json

{"ts": "2026-11-26T12:02:12.589321+00:00", "level": "INFO", "service": "observable-agent", "instance": "0f39af227982", "event": "llm_error", "trace_id": "29c5d6c850863ad4e9867a72c1b336b1", "span_id": "c345ed791c02adf4", "request_id": "96147524db23", "error": "Upstream LLM error: 503 Service Unavailable (mock)"}

```

Jaeger dùng API v3 `/api/v3/traces/<id>` trả OTLP JSON; helper đã được điều chỉnh. Trace chi tiết lấy từ lượt traffic mới sau chaos. [Trace summary](evidence/trace-summary.json), [log JSON](evidence/observability-agent.jsonl).

## 5. Benchmark scaling (Locust headless, 100 users, 2 phút)

Hai lượt cùng model/KB, error rate 0.01, slow rate 0.03, wait_time 0.5–2 giây, trọng số /ask:/health = 10:1. Bảng chỉ lấy dòng **POST /ask** từ CSV:

| Instance | Requests /ask | RPS /ask | p50 ms | p95 ms | p99 ms | Failures | Error rate |
|---|---|---|---|---|---|---|---|
| 1 | 6902 | 58.02 | 200 | 830 | 1700 | 68 | 0.99% |
| 3 | 7095 | 59.62 | 200 | 270 | 1700 | 69 | 0.97% |

Scale 1→3: RPS /ask tăng **2.76%**, p95 giảm **67.47%**, p99 giữ 1700 ms do nhánh mock chậm. Fixed users và think time chưa ép tới throughput tối đa; scale giảm queueing nhưng không loại bỏ delay upstream.

Dòng Aggregated (gồm /health) có RPS lần lượt 63.59/65.60; không so trực tiếp với bảng /ask hoặc RPS của develop workload khác.

Hai lượt đầu không hợp lệ do Compose run locust reset replica về 2 (`evidence/locust-scale-*-invalid-replicas.txt`). Đo lại bằng `run --no-deps --rm locust` sau `up --scale agent=1/3`, chờ DNS 15 giây. [Kiểm tra replica mỗi 5 giây](evidence/scale-replica-observations.json) xác nhận đúng số instance. [Runner](scripts/run_scaling_benchmark.py).

## 6. Kết luận và giới hạn

Percentile giúp phát hiện tail latency; retrieval cải thiện correctness nhưng tăng token; metrics, traces, logs và eval cần kết hợp để đánh giá hệ thống. Báo cáo đã được học viên review; AI usage được khai báo trong bài nộp.

Hạn chế: mock KB, token ước lượng theo ký tự, mỗi cấu hình đo một lượt, RNG không cố định, host dùng chung, dataset nhỏ và keyword matching. Prometheus nội suy histogram, Locust làm tròn percentile. Không suy rộng sang LLM thật.

Production cần đo provider/GPU latency, queue depth, cache hit, Redis availability/latency, gateway 5xx, quality và cost/câu đúng theo tenant; bổ sung timeout, retry/backoff, circuit breaker và burn-rate alerts. Cân nhắc trace sampling nhưng ưu tiên trace lỗi/chậm; scale-to-zero cần collector/export phù hợp.

Alert rules gốc đạt **promtool SUCCESS** ([output](evidence/alert-rule-tests.txt)). Stack local đã dọn; Railway Agent/Redis giữ chạy để chấm bài.

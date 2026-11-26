"""Build the Vietnamese report directly from collected JSON/CSV evidence."""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def table(headers, rows):
    return "\n".join(["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)] +
        ["| " + " | ".join(map(str, row)) + " |" for row in rows])


def main():
    env = read("evidence/benchmark-baseline-environment.json")
    loads = [read(f"reports/load_v2_c{c}.json") for c in (1, 10, 50, 100)]
    tails = [read(f"reports/load_v2_slow_{rate}.json") for rate in ("0", "0.03", "0.1")]
    evals = [read(f"reports/{name}.json") for name in ("eval_v1", "eval_v2", "eval_v2_fixed")]
    traces = read("evidence/trace-summary.json")
    alerts = read("evidence/alert-observations.json")
    query = read("evidence/observability-queries.json")
    def qvalue(name):
        return float(query[name]["data"]["result"][0]["value"][1])
    scales, aggregated = [], []
    for n in (1, 3):
        with (ROOT / f"benchmark-results/scale_{n}_stats.csv").open(encoding="utf-8") as source:
            rows = list(csv.DictReader(source))
        scales.append(next(row for row in rows if row["Name"] == "/ask"))
        aggregated.append(next(row for row in rows if row["Name"] == "Aggregated"))
    concurrency = table(["Concurrency", "Total / 200", "RPS", "p50 (ms)", "p95 (ms)", "p99 (ms)", "Error rate", "SLO"], [
        [r["concurrency"], f'{r["total_requests"]} / {r["status_codes"].get("200",0)}', r["rps"], r["latency_ms"]["p50"], r["latency_ms"]["p95"], r["latency_ms"]["p99"], f'{r["error_rate"]:.2%}', "PASS" if r["slo"]["passed"] else "FAIL"] for r in loads])
    tail_table = table(["MOCK_SLOW_RATE", "avg (ms)", "p95 (ms)", "p99 (ms)", "RPS", "Error rate", "SLO"], [
        [rate, r["latency_ms"]["avg"], r["latency_ms"]["p95"], r["latency_ms"]["p99"], r["rps"], f'{r["error_rate"]:.2%}', "PASS" if r["slo"]["passed"] else "FAIL"] for rate, r in zip((0, .03, .1), tails)])
    quality = table(["Chỉ số", "Agent v1", "Agent v2", "V2 sau sửa KB"], [
        ["Accuracy", *[f'{r["passed"]}/{r["total"]} ({r["accuracy"]:.2%})' for r in evals]],
        ["Avg tokens/câu", *[r["avg_tokens"] for r in evals]],
        ["Tổng cost USD (mô phỏng)", *[f'{r["total_cost_usd"]:.6f}' for r in evals]],
        ["Cost/câu đúng USD", *[f'{r["cost_per_correct_usd"]:.8f}' if r["cost_per_correct_usd"] is not None else "N/A" for r in evals]],
        ["Latency p95 ms", *[r["latency_ms"]["p95"] for r in evals]],
        ["HTTP errors", *[r["errors"] for r in evals]],
        ["Quality gate", *["PASS" if r["quality_gate"]["passed"] else "FAIL" for r in evals]],
    ])
    scale_table = table(["Instance", "Requests /ask", "RPS /ask", "p50 ms", "p95 ms", "p99 ms", "Failures", "Error rate"], [
        [n, r["Request Count"], f'{float(r["Requests/s"]):.2f}', r["50%"], r["95%"], r["99%"], r["Failure Count"], f'{int(r["Failure Count"])/int(r["Request Count"]):.2%}'] for n, r in zip((1,3),scales)])
    firing = alerts["first_firing_seconds"]
    slow, error = traces["slow"], traces["error"]
    instance_rows = query["rps_by_instance"]["data"]["result"]
    instance_table = table(["Instance (Docker IP tại lúc scrape)", "RPS /ask"], [[row["metric"]["instance"], f'{float(row["value"][1]):.2f}'] for row in instance_rows])
    token_rows = query["tokens_per_second"]["data"]["result"]
    tokens = {row["metric"]["type"]: float(row["value"][1]) for row in token_rows}
    scale_rps_change = (float(scales[1]["Requests/s"])/float(scales[0]["Requests/s"])-1)*100
    scale_p95_change = (float(scales[1]["95%"])/float(scales[0]["95%"])-1)*100
    wrong = [r for r in evals[1]["results"] if not r["passed"]]
    wrong_table = table(["ID", "Keyword thiếu ban đầu", "Sửa implementation"], [[r["id"], ", ".join(r["missing_keywords"]), "Thêm tài liệu JWT so với API key" if r["id"] == "security-02" else "Thêm tài liệu HPA/CPU/memory/custom metrics"] for r in wrong])
    report = f'''# Benchmark & Observability Report — Day 14

**Họ tên:** Nguyễn Minh Nhân · MSSV 2A202603723
**Ngày chạy:** 26/11/2026 (Asia/Saigon)
**Môi trường:** Windows 11 host; Docker Desktop 4.99.0, Engine 29.9.3; Python {env['python'].split()[0]} Linux trong virtualenv riêng `/opt/lab-venv`, `os.name={env['os_name']}`. Kernel {env['platform']}; Docker có 12 vCPU, 16.65 GB RAM khả dụng (15.50 GiB). Mỗi agent production giới hạn 0.5 CPU / 256 MiB theo Compose.

Đây là báo cáo trên **mock LLM**, không gọi provider thật. Cost là token estimate × đơn giá mô phỏng; không phải hóa đơn Railway hay hiệu năng của LLM production.

## 1. SLO của agent

| SLI | SLO | Lý do |
|---|---|---|
| p95 `/ask` develop | ≤ 500 ms | Ngưỡng mặc định của script, giữ nguyên xuyên suốt |
| Error rate develop | ≤ 2% | Ngưỡng mặc định; lỗi upstream mock vẫn được tính là lỗi |
| Accuracy quality gate CI | ≥ 85%, không regression | Gate tự động trước merge |
| Accuracy sau sửa KB | 100% (23/23) | Mục tiêu CP7, không thay dataset/pass-threshold |

Alert production có ngưỡng riêng trong file đề bài: error >5% trong 1 phút, p95 >1 giây trong 2 phút, instance down 30 giây, cost burn >2 USD/giờ trong 2 phút. Không sửa threshold hay `for` để lấy PASS.

## 2. Benchmark hiệu năng (develop, load_test.py)

Workload: 300 request/lượt, sáu câu hỏi cố định trong script, v2 port 8002, model mock-llm-small; latency cơ bản 120 ms, jitter 60 ms, retrieval 20 ms; MOCK_ERROR_RATE=0.01. Các lần so slow rate dùng cùng concurrency 20. Warm-up theo script không tính vào report; latency percentile chỉ tính response 200, error rate tính mọi request. Mỗi cấu hình chỉ có một lượt, không phải confidence interval.

### 2.1 Concurrency vs latency (v2 trước sửa KB)

{concurrency}

Bằng chứng: `reports/load_v2_c1.json`, `load_v2_c10.json`, `load_v2_c50.json`, `load_v2_c100.json`; [command/output thật](evidence/benchmark-baseline.txt).

RPS không tăng tuyến tính. Ở concurrency 100, p95 **{loads[3]['latency_ms']['p95']} ms** vượt 500 ms, script trả exit 1. Không loại lượt này hay nâng SLO. Queueing, connection scheduling và tài nguyên host dùng chung có thể làm cả median tăng. Trong phiên đo có các Docker build/stack khác đang hoạt động; chưa có CPU profile riêng nên không kết luận đây là trần throughput thuần của agent. Cần máy/cửa sổ đo ổn định và nhiều lượt để kiểm chứng nguyên nhân.

### 2.2 Tail latency

{tail_table}

Các file `reports/load_v2_slow_0.json`, `load_v2_slow_0.03.json`, `load_v2_slow_0.1.json` được sinh bởi script gốc với --out. Slow rate 0.03 làm p99 tăng từ {tails[0]['latency_ms']['p99']} lên {tails[1]['latency_ms']['p99']} ms, trong khi average chỉ từ {tails[0]['latency_ms']['avg']} lên {tails[1]['latency_ms']['avg']} ms. Khi tỷ lệ chậm vượt 5%, p95 cũng bị kéo vào nhánh chậm: {tails[2]['latency_ms']['p95']} ms ở slow rate 0.1. Vì vậy SLO đặt theo percentile thay vì chỉ average.

## 3. Benchmark chất lượng (eval/run_eval.py)

Dataset giữ nguyên, 23 câu, score keyword/pass-threshold mặc định 0.6. Cả v1/v2 dùng MOCK_ERROR_RATE=0 khi eval để cô lập chất lượng khỏi lỗi HTTP ngẫu nhiên; slow rate vẫn 0.03. KB v2 chưa sửa được đo trước; sau thay đổi tắt rồi chạy lại v2. Manifest lưu SHA256 dataset và mock trước/sau trong evidence/benchmark-*-environment.json.

{quality}

V1 gate dùng min-accuracy 0.8, v2 ban đầu 0.8 + baseline v1, lượt cuối 1.0 + baseline v2. Khác ngưỡng gate được ghi rõ; accuracy/keyword threshold không đổi. Baseline v1/v2 có cùng workload và dataset; không chỉnh đáp án.

{wrong_table}

Hai entry tài liệu được thêm vào KNOWLEDGE_BASE trước entry khái quát để tránh tie keyword match chọn nhầm tài liệu cũ. Không thay thuật toán eval, dataset hoặc canned response chỉ cho từng ID. Thay đổi được đồng bộ sang production/utils/mock_llm.py.

V2 sau sửa có **{len(evals[2]['quality_gate']['regressions'])} regression** so với v2 ban đầu; gate 100% PASS. Retrieval làm prompt/token dài hơn nhưng số câu đúng tăng mạnh, nên cost/câu đúng hữu ích hơn cost/câu. So với v1, v2 fixed tăng accuracy {(evals[2]['accuracy']-evals[0]['accuracy'])*100:.2f} điểm %, không suy ra chất lượng LLM thật từ keyword eval nhỏ này.

Latency p95 của eval fixed là {evals[2]['latency_ms']['p95']} ms, so với {evals[1]['latency_ms']['p95']} ms của v2 ban đầu. Lượt fixed có {sum(row['latency_ms'] > 1000 for row in evals[2]['results'])} câu trên 1 giây, baseline v2 có {sum(row['latency_ms'] > 1000 for row in evals[1]['results'])}; MOCK_SLOW_RATE vẫn 0.03 và chỉ có 23 mẫu. Vì vậy không gán toàn bộ chênh lệch p95 cho thay đổi KB; cần lặp đo/kiểm soát RNG và host để kết luận regression latency. Quality gate hiện kiểm accuracy/regression câu trả lời, không tự kiểm latency.

[Workflow CI](.github/workflows/eval.yml) chạy agent, chờ /health, gọi eval --min-accuracy 0.85 và --baseline reports/eval_v2.json. Exit 1 làm step/job fail. Để chặn merge thực sự cần bật required status check/branch protection trên GitHub; workflow chưa chạy trên GitHub vì chưa commit/push. Lượt eval local tương ứng đã được kiểm chứng.

## 4. Observability stack (production)

### 4.1 Screenshot và Exercise 7.1/7.4

- [x] [Grafana dashboard có tải](screenshots/grafana-dashboard.png)
- [x] [Trace chậm thật](screenshots/jaeger-slow-trace.png)
- [x] [Trace lỗi thật](screenshots/jaeger-error-trace.png), raw span có exception event
- [x] [Prometheus Alerts có ít nhất hai alert đồng thời firing](screenshots/prometheus-alert-firing.png)

Snapshot PromQL tại [observability-queries.json](evidence/observability-queries.json): p95 **{qvalue('p95_seconds')*1000:.2f} ms**, avg **{qvalue('avg_seconds')*1000:.2f} ms**, error rate **{qvalue('error_rate'):.2%}**. Snapshot và screenshot được lấy gần nhau, dùng cửa sổ rate 1 phút nên không bắt buộc bằng số aggregate toàn lượt Locust.

{instance_table}

Traffic được chia qua ba instance; không nhất thiết tuyệt đối bằng nhau vì keep-alive, thời gian request và cửa sổ sampling. Input tokens/s {tokens.get('input',0):.2f} lớn hơn output tokens/s {tokens.get('output',0):.2f} vì prompt gồm system prompt + câu hỏi + retrieval context. Nginx trả **404** cho /metrics; Prometheus scrape trực tiếp từng agent trong network nội bộ. [HTTP kiểm tra](evidence/nginx-metrics-blocked.txt), [metrics thật](evidence/production-metrics.txt), [targets](evidence/prometheus-targets.json).

Exercise 7.1: Counter là http_requests_total/llm_tokens_total, Gauge là agent_in_flight_requests, Histogram là http_request_duration_seconds. Đã thêm Histogram **agent_question_length_chars** vào develop, không dùng label theo độ dài. Middleware dùng route template và unmatched, tránh tạo hàng nghìn time series khi bot quét URL ngẫu nhiên. Không đưa user_id/request_id vào label metrics.

Host Windows dành riêng dải 4304–4403 nên 4318 không bind được. Compose cho phép OTLP_HOST_PORT; local .env đặt 14318. **Nội bộ vẫn http://jaeger:4318**, Prometheus vẫn scrape agent:8000/metrics, Grafana vẫn query prometheus:9090. [otlp-routing.json](evidence/otlp-routing.json) ghi mapping 14318→4318, health Grafana, service observable-agent trong Jaeger; trace thực tế xác nhận exporter hoạt động. Biến host port không được dùng trong network nội bộ.

### 4.2 Thí nghiệm phá hệ thống

| Thí nghiệm | Cấu hình | Alert firing | Từ lúc bắt đầu thay cấu hình đến lần quan sát firing |
|---|---|---|---|
| A | MOCK_ERROR_RATE=0.2 | AgentHighErrorRate | {firing['AgentHighErrorRate']:.2f} giây |
| B | MOCK_SLOW_RATE=0.3 | AgentHighLatencyP95 | {firing['AgentHighLatencyP95']:.2f} giây |
| C | Model large | Chưa thực hiện riêng | Không có số đo |
| D | Pause một instance | Chưa thực hiện | Không có số đo |
| E | v1 không retrieval | Phân tích từ code, không chạy chaos riêng | Không có số đo |

A và B được bật **cùng lúc** trong lượt chaos 30 users/ramp 5, 4 phút. Hai điều kiện riêng đi qua pending→firing; đây không phải hai thí nghiệm cô lập yếu tố. Quan sát mỗi 5 giây, nên thời điểm firing có sai số polling khoảng 5 giây, bao gồm thời gian recreate container và scrape/evaluate. [Chuỗi alert thật](evidence/alert-observations.json), [mốc bắt đầu](evidence/chaos-start.json), [Locust chaos](evidence/locust-chaos.txt). LLMCostBurnRateHigh cũng xuất hiện nhưng đã chịu ảnh hưởng tải trước, không lấy nó làm bằng chứng thời gian phản ứng của A/B.

E có thể làm quality giảm trong khi latency/error vẫn đẹp: cần golden dataset quality gate, tập câu production đã ẩn danh, đánh giá semantic/đúng nghiệp vụ và theo dõi feedback. Metric hạ tầng không đo correctness. Lỗi 504 do Nginx chờ timeout có thể không nằm trong counter của app; cần metric/synthetic check ở gateway. Alert for:0s dễ nhiễu, for:30m bỏ sót sự cố ngắn nhưng nghiêm trọng.

### 4.3 Debug bằng trace

Trace chậm dài nhất trong các llm_call thu được ở lượt tạo traffic lưu bằng chứng (không khẳng định dài nhất toàn bộ lịch sử):

- trace_id: `{slow['trace_id']}`
- Tổng thời gian: **{slow['duration_ms']:.3f} ms**
- Span chính: **{slow['llm_span']}**, **{slow['llm_duration_ms']:.3f} ms**, **{slow['llm_percent']:.2f}%** tổng trace
- [Raw trace OTLP JSON](evidence/jaeger-slow-trace.json)

```json
{json.dumps(next(row for row in slow['logs'] if row['event']=='llm_call'), ensure_ascii=False)}
```

Trace lỗi: `{error['trace_id']}`, tổng {error['duration_ms']:.3f} ms; span LLM status ERROR, event exception trong [raw trace](evidence/jaeger-error-trace.json). Log cùng trace_id:

```json
{json.dumps(next(row for row in error['logs'] if row['event']=='llm_error'), ensure_ascii=False)}
```

Jaeger image thực tế dùng API v3 `/api/v3/traces/<id>` trả OTLP JSON; helper đã được điều chỉnh theo API thật. Sau lượt chaos, stack được dọn rồi bật ngắn lại để chụp rõ span Details/exception bằng traffic mới; các trace ở mục này thuộc lượt chụp chi tiết đó. Không replay hoặc tạo span giả. [Trace summary](evidence/trace-summary.json) và [log JSON](evidence/observability-agent.jsonl) giữ đối chiếu.

## 5. Benchmark scaling (Locust headless, 100 users, 2 phút)

Model/KB/error rate=0.01/slow rate=0.03 giống nhau giữa hai lượt; wait_time của Locust là 0.5–2 giây, task /ask:/health có trọng số 10:1. Dưới đây chỉ lấy dòng **POST /ask** từ CSV, không trộn với /health:

{scale_table}

RPS /ask thay đổi **{scale_rps_change:+.2f}%**, p95 **{scale_p95_change:+.2f}%** khi 1→3 instance; p99 vẫn {scales[1]['99%']} ms do nhánh mock chậm. Ba instance giảm phần queueing ở p95 nhưng không bỏ được delay upstream mô phỏng. Với fixed users + think time, workload không ép tới throughput tối đa; RPS không tăng 3 lần không đồng nghĩa scale không hoạt động.

Dòng Aggregated (gồm /health) có RPS lần lượt {float(aggregated[0]['Requests/s']):.2f}/{float(aggregated[1]['Requests/s']):.2f}; không so trực tiếp với bảng /ask hoặc RPS của develop workload khác.

Đã phát hiện Compose run locust có thể reset agent về deploy.replicas=2 khi dựng dependency. Hai lượt ban đầu bị loại khỏi kết luận, log giữ tại evidence/locust-scale-*-invalid-replicas.txt. Hai CSV cuối được đo lại bằng **run --no-deps --rm locust** sau up --scale agent=1/3, chờ DNS 15 giây. [Quan sát replica mỗi 5 giây](evidence/scale-replica-observations.json) xác nhận đúng số container trong cả hai lượt. [Runner tái hiện](scripts/run_scaling_benchmark.py).

## 6. Kết luận và giới hạn

Ba kết luận từ dữ liệu: percentile phát hiện nhóm người dùng chậm mà average bỏ sót; retrieval cải thiện correctness nhưng tăng token; metrics/traces/log và eval trả lời các câu hỏi khác nhau nên cần dùng cùng nhau. Đây là phân tích Codex hỗ trợ, học viên chưa xác nhận reflection cá nhân.

Hạn chế: mock trả nội dung từ KB, token theo ký tự; một lượt đo mỗi cấu hình, RNG không cố định; host dùng chung cho build và runtime; dataset nhỏ/keyword matching; histogram Prometheus nội suy theo bucket còn Locust percentile có làm tròn. Không suy rộng các số này sang provider LLM thật hay production ngoài máy lab.

Khi triển khai thật cần đo GPU/provider latency, timeout/retry/backoff và circuit breaker, queue depth, cache hit, cost trên câu đúng theo tenant, Redis latency/availability, gateway 5xx, chất lượng câu trả lời và burn rate theo SLO. Với traffic cao cân nhắc sampling trace (ít chi phí hơn nhưng có thể bỏ lỡ lỗi hiếm), đồng thời giữ đầy đủ trace lỗi/chậm khi phù hợp. Prometheus pull thuận lợi cho service ổn định; môi trường scale-to-zero cần thiết kế collector/export phù hợp.

Alert rules nguyên bản đã **promtool SUCCESS**: [output](evidence/alert-rule-tests.txt). Stack local được dọn đúng project sau thu bằng chứng; cloud Agent/Redis được giữ cho chấm bài. Không chỉnh ngưỡng để che các SLO FAIL.
'''
    (ROOT / "BENCHMARK_REPORT.md").write_text(report, encoding="utf-8")
    print("BENCHMARK_REPORT.md generated from actual evidence")


if __name__ == "__main__":
    main()

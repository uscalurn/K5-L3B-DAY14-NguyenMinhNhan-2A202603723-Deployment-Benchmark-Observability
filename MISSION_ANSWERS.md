# Mission Answers — Day 14

## Part 1 — Localhost vs Production (Exercise 1.1–1.3)

### 1.1 Anti-pattern

Đối chiếu [develop/app.py](01-localhost-vs-production/develop/app.py):

| Vị trí | Vấn đề | Hậu quả |
|---|---|---|
| Dòng 17–18 | Secret và database URL hardcode | Public repository/lịch sử Git làm lộ thông tin truy cập |
| Dòng 21 | DEBUG bật cố định | Khó kiểm soát hành vi giữa môi trường |
| Dòng 33–38 | print nội dung và key | Secret có thể lan sang log aggregator |
| Dòng 51–52 | Bind localhost, port 8000 cố định | Container/cloud không nhận đúng traffic và PORT platform |
| Dòng 53 | reload luôn bật | Process giám sát source không phù hợp production |
| Không có health/readiness | Platform không phân biệt process sống với service sẵn sàng | Khó phát hiện và cô lập lỗi |
| Không có lifecycle cleanup trong app | Không có chỗ dọn connection/resource của ứng dụng | Shutdown có thể không dọn tài nguyên; uvicorn vẫn có cơ chế drain mặc định |

Ví dụ sửa cụ thể: key ở develop dòng 17 được chuyển thành `os.getenv("OPENAI_API_KEY", "")` tại production/config.py dòng 27. Không cần key thật vì lab dùng mock.

### 1.2 Chạy develop

```bash
cd 01-localhost-vs-production/develop
pip install -r requirements.txt
python app.py
curl -i -X POST 'http\://localhost:8000/ask?question=Hello'
```

Đã gọi HTTP 200 và nhận câu trả lời mock. [Output thật](evidence/part1-develop.txt). Endpoint nhận **query parameter**, JSON body đơn thuần bị 422.

### 1.3 So sánh

| Feature | Develop | Production | Giải thích |
|---|---|---|---|
| Config/secrets | Giá trị cố định | Settings lấy env | Cùng code/image, cấu hình khác theo môi trường; tách secret khỏi Git |
| Port/bind | localhost:8000 | HOST/PORT từ env | Cho phép reverse proxy và platform cấp port |
| Health | Không có | `GET /health` dòng 136 | Liveness cho biết process còn phục vụ |
| Readiness | Không có | `GET /ready` dòng 153 | Có thể tạm ngừng route khi startup/shutdown |
| Logging | print, log cả key | Ý định log JSON, không log key | Dễ tìm theo field và tránh rò rỉ; formatter mẫu vẫn có hạn chế bên dưới |
| Shutdown | Không có cleanup app | Lifespan startup/shutdown | Dọn tài nguyên sau khi uvicorn drain request |

[Output production](evidence/part1-production.txt) có `/health`, `/ready`, `POST /ask` → 200; body thiếu question → 422. Dừng từng server trước khi dùng lại cổng.

Logging mẫu chưa escape JSON lồng; Part 6 dùng `json.dumps` và test quotes/newline. Bản production chạy bằng `python app.py` để tránh xung đột signal handler khi chạy qua uvicorn.

Dev/prod parity giữ môi trường và cấu hình tương đồng. Stateless tách state sang Redis để các process dùng chung.

## Part 2 — Docker (Exercise 2.1–2.4)

### 2.1 Bốn câu hỏi

1. Base image thật của develop là **python:3.11** (full), không phải slim như ví dụ trong Instructor Guide.

2. `WORKDIR /app` đặt thư mục làm việc cho COPY/RUN/CMD tiếp theo.

3. COPY requirements trước RUN pip rồi mới COPY source giúp giữ layer cài dependencies khi chỉ source đổi. Pip `--no-cache-dir` khác Docker layer cache.

4. CMD là lệnh/đối số mặc định và có thể thay bằng lệnh sau tên image. ENTRYPOINT xác định executable; CMD thường cung cấp đối số mặc định. Exec form/exec trong shell giúp PID 1 nhận signal.

### 2.2 Build và chạy

Build từ **gốc repository**:

```bash
docker build -f 02-docker/develop/Dockerfile -t my-agent:develop .
docker build -f 02-docker/production/Dockerfile -t my-agent:advanced .
docker images my-agent
```

[Build develop](evidence/docker-develop-build.txt), [build production](evidence/docker-production-build.txt), [HTTP container develop](evidence/part2-develop-http.txt).

### 2.3 Multi-stage và kích thước đo thực tế

| Image | Bytes | MiB (bytes / 2^20) |
|---|---:|---:|
| my-agent:develop | 1667783834 | 1590.52 |
| my-agent:advanced | 239815353 | 228.71 |

Giảm 85.62% theo kích thước inspect. [Số đo gốc](evidence/part2-image-sizes.txt).

Builder cài dependencies và build tools; runtime chỉ copy packages, source, dùng slim và non-root. Dung lượng giảm nhờ cả base slim và multi-stage; runtime vẫn có pip.

COPY requirements trước source giúp cache dependency layer. Chưa đo riêng thời gian rebuild. Ví dụ Go là tài liệu mở rộng.

### 2.4 Compose/networking

```mermaid
flowchart LR
    Client -->|HTTP :80| Nginx
    Nginx -->|agent:8000| Agent
    Agent -. REDIS_URL .-> Redis
    Agent -. QDRANT_URL .-> Qdrant
```

Stack gồm Agent, Redis, Qdrant và Nginx. DNS dùng tên service; localhost là container hiện tại. Redis/Qdrant có volume và healthcheck. App mock chưa chứng minh vector search thật.

Dùng `docker compose -p k5-day14-docker -f 02-docker/production/docker-compose.yml up -d --build` sau khi tạo `.env.local` trống. [ps](evidence/part2-compose-ps.txt), [health qua Nginx](evidence/part2-nginx-health.txt) và [POST qua Nginx](evidence/part2-nginx-ask.txt) đều xác minh được; cuối phiên dọn đúng project.

`.dockerignore` loại env/secrets, venv/cache/Git để tránh rò dữ liệu và context lớn. Mount dữ liệu đọc bằng `-v /host/data:/app/data:ro`; không đóng gói secret vào image.

## Part 3 — Cloud Deployment (Exercise 3.1 hoặc 3.2, và 3.3)

**Public URL đã xác minh:** https\://agent-production-7fa72dfb.up.railway.app. Project Railway gồm Agent + Redis chạy trong phạm vi Free Trial/credit. Bốn self-test trả **200/200/401/200**; REDIS_URL dùng reference variable. Xem [DEPLOYMENT.md](DEPLOYMENT.md), [self-test thật](evidence/cloud-self-test.json) và [metadata không secret](evidence/cloud-deployment.json). Đã đủ [ảnh dashboard](screenshots/dashboard.png), [ảnh service running](screenshots/running.png) và [ảnh self-test](screenshots/test.png); ảnh không lộ key.

| Nội dung | railway.toml | render.yaml |
|---|---|---|
| Định dạng/phạm vi | TOML, cấu hình build/deploy service | YAML Blueprint, mô tả service và env vars |
| Build | DOCKERFILE, DockerfilePath | runtime docker, rootDir và dockerContext |
| Health | healthcheckPath=/health | healthCheckPath=/health |
| Secrets | Đặt bên ngoài qua dashboard/CLI | generateValue cho API key, sync:false cho Redis URL |
| Redis | Gắn variable reference từ service Redis | Nhập connection URL được phép dùng; cấu hình hiện tại không tự tạo Redis |

Hai cấu hình dùng chung Dockerfile Part 6, CMD đọc PORT, hai worker chia state qua Redis.

Exercise 3.3 — đọc file Cloud Run có sẵn:

1. Cloud Build dự kiến cài requirements và chạy pytest; bước này phải thành công trước build image.

2. Build image gắn COMMIT_SHA và latest, có cache-from latest, sau đó push registry.

3. gcloud deploy image lên Cloud Run tại asia-southeast1, đặt CPU/memory/timeout và min/max instances; secrets lấy từ Secret Manager.

4. service.yaml khai báo concurrency 80, min 1/max 10, health/readiness probe và biến môi trường. Chưa deploy Cloud Run.

5. Pipeline mẫu thiếu `set -e`: echo sau pytest có thể che exit code. Cần fail-fast; chưa chạy CI này.

Serverless có cold start, giới hạn thời gian/concurrency và connection tới backing services; workload agent dài có thể cần worker/queue. Quyết định nền tảng dựa trên workload và vận hành, không mặc định serverless luôn tốt.

## Part 4 — API Security (Exercise 4.1–4.4)

### 4.1 API key

`verify_api_key` dùng `APIKeyHeader(auto_error=False)`. **Contract mẫu Part 4:** thiếu key → 401; sai key → 403; key đúng → 200. **Part 6:** cả thiếu và sai → 401.

[Output curl -i thật](evidence/part4-api-key.txt) đã che key. Key trong runner được tạo ngẫu nhiên trong memory; tránh in key từ entrypoint demo bằng cách chạy uvicorn trực tiếp.

Rotate key bằng cách cấp key mới ngoài Git, chuyển client, thu hồi key cũ; khi rò rỉ phải revoke ngay và điều tra log/usage. Không chỉ xóa file khỏi working tree.

### 4.2 JWT

Đã gọi `POST /auth/token` bằng tài khoản demo student, nhận token và dùng `Authorization: Bearer ...` trong memory. Token/hint đã che trong evidence. JWT chứa sub/role/iat/exp, server kiểm chữ ký HS256 và thời hạn; thiếu auth 401, JWT sai 403 theo demo. Tài khoản demo công khai không phải tài khoản cloud.

### 4.3 Rate limiting

Mẫu dùng deque timestamps theo user trong cửa sổ trượt 60 giây: user 10 req/phút, admin 100; admin có quota cao hơn, **không bypass vô hạn**. State RAM chỉ phù hợp demo một process.

[Output thật gồm 20 lần curl -i](evidence/part4-jwt-rate-limit.txt): 10 request đầu 200, 10 request sau 429, có Retry-After. Input rỗng 422 và user thường vào endpoint admin 403. Rate limit giữ nguyên 10/phút.

### Output HTTP thực tế cho CP3

Response từ bằng chứng CP3 (đã che credential):

```http
HTTP/1.1 401 Unauthorized
date: Thu, 26 Nov 2026 11:28:52 GMT
server: uvicorn
content-length: 67
content-type: application/json

{"detail":"Missing API key. Include header: X-API-Key: <your-key>"}
```

```http
HTTP/1.1 200 OK
date: Thu, 26 Nov 2026 11:28:52 GMT
server: uvicorn
content-length: 122
content-type: application/json

{"question":"Hello","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận."}
```

```http
HTTP/1.1 429 Too Many Requests
date: Thu, 26 Nov 2026 11:28:55 GMT
server: uvicorn
x-ratelimit-limit: 10
x-ratelimit-remaining: 0
x-ratelimit-reset: 1795692595
retry-after: 59
content-length: 98
content-type: application/json
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin

{"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":59}}
```

### 4.4 Cost guard

Rate limit bảo vệ tốc độ; cost guard bảo vệ tổng tiền khi request có số token hoặc đơn giá lớn. Đọc cost_guard mẫu cho thấy budget **$1/ngày/user, $10/ngày toàn cục**, lưu RAM; không ghi nhầm là implementation $10/tháng Redis đã có.

Thiết kế cho yêu cầu $10/tháng trong CODE_LAB: key `budget:<user>:YYYY-MM`, tính input/output tokens theo giá, Lua kiểm `spent + reserved + estimated <= 10` rồi reserve nguyên tử, ghi cost thực sau generation và release reservation; key tháng mới reset tự nhiên, TTL để dọn dữ liệu. Không dùng GET rồi INCR rời rạc khi có nhiều worker.

Part 6 triển khai biến thể **daily/global trong Redis** đúng contract K5, có test concurrent budget thật. Giới hạn demo: token count là ước lượng, field budget_remaining_usd trong response ask của mẫu đang trả used cost; dùng /me/usage để xem số còn lại đúng.

API key hợp internal/B2B; JWT phù hợp xác thực user có thời hạn/role; OAuth2 phù hợp delegated authorization. Quota cần dựa vào tài nguyên, chi phí, tenant và đo tải.

## Part 5 — Scaling & Reliability (Exercise 5.1–5.5)

### 5.1 Health/readiness

Liveness phản ánh process sống, tránh phụ thuộc Redis để không restart dây chuyền. Readiness phải loại instance khỏi traffic khi backing service không dùng được. Part 6 đã kiểm /health=200, /ready=503 khi Redis không kết nối được.

### 5.2 Graceful shutdown

Chạy mẫu develop bằng `python app.py`, gửi request rồi SIGTERM khi đang xử lý. [Kết quả POSIX](evidence/part5-graceful.json): request 200 và exit 0. Uvicorn ngừng nhận connection mới, drain request rồi chạy lifespan cleanup. SIGKILL không có cơ hội cleanup.

### 5.3–5.5 Stateless/load balancing

Stack trên cổng **8080**, endpoint **POST /chat**:

```bash
cd 05-scaling-reliability/production
touch .env.local
docker compose -p k5-day14-scaling up -d --build --scale agent=3
python test_stateless.py
docker compose -p k5-day14-scaling down
```

[ps ba instance](evidence/part5-compose-ps.txt), [output script được cung cấp](evidence/part5-stateless.txt): năm câu trong cùng session, history có đủ mười message qua Redis; served_by cho biết request đi qua nhiều instance. Script gốc **không dừng instance**.

Thí nghiệm failure riêng: dừng một container đã đối chiếu label project, gửi tiếp sáu request cùng session, tất cả thành công ở instance khác; history đủ 14 message, container dừng exit 0. [JSON](evidence/part5-instance-failure.json), [output](evidence/part5-instance-failure.txt). Khắc phục timeout Nginx bằng proxy_connect_timeout=1s, proxy_read_timeout=5s và retry timeout 7s; chạy lại với assertion giữ nguyên.

Redis giữ session khi request đổi instance hoặc process chết. Demo Part 5 còn fallback RAM và chưa bảo vệ cập nhật history đồng thời. Part 6 fail-closed khi mất Redis, rate/cost state luôn dùng Redis.

## Part 6 — Final Project / CP5

Implementation: [06-lab-complete](06-lab-complete/README.md).

- Config env, API key constant-time, validation question, liveness/readiness tách biệt.

- Sliding window Redis sorted set dùng Lua + Redis TIME, identity hash key, không lưu key thật.

- Ngân sách ngày UTC trong Redis, reserve trước generation, record cost và giải phóng phần giữ chỗ trong transaction. Token của mock ước lượng theo ký tự; không phải billing provider.

- JSON Formatter escape đúng dấu nháy/newline; request ID được kiểm format, trả cả header và log.

- Redis connect/read timeout 1 giây, lỗi dependency → 503 an toàn. Mock hiện tại không có retry/timeout upstream riêng vì contract không yêu cầu; khi dùng provider thật cần thêm.

- Uvicorn quản lý SIGTERM và drain request, lifespan đóng Redis. Docker CMD exec, hai workers, non-root, healthcheck đọc PORT.

- Multi-stage image đo thật dưới 500 MiB, Compose agent + Redis persistent/noeviction.

- railway.toml/render.yaml đã chuẩn bị; Railway deploy Part 6 thành công với Redis và public URL.

### Output “Checklist Deliverable” nguyên bản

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
  Result: 12/12 tiêu chí đạt · 44/44 checks passed
  🎉 PASS 12/12 — PRODUCTION READY! Deploy nào!
\\================================================================
```

Toàn bộ output cuối: [production-readiness-final.txt](evidence/production-readiness-final.txt), **44/44 checks** gồm public URL. [Năm test bổ sung](evidence/part6-tests.txt) chạy với Redis thật: atomic rate limit, atomic budget, auth/validation/refund, Redis failure, JSON logging.

Graceful shutdown được kiểm thử trên Linux POSIX (Docker Desktop/WSL2). Chưa kiểm thử Ubuntu WSL2 native; xem FINAL_STATUS.md.

Giới hạn production còn lại: worker chết sau reservation có thể giữ phần pending đến hết cửa sổ ngày (fail-closed); Redis single node là dependency chung; chưa có request timeout/provider retry, TLS/rotation tập trung hoặc quota theo tenant. Conversation history là mở rộng không tính điểm, chưa thêm vào Part 6.

## Part 7

Các câu trả lời Exercise 7.1–7.7, số JSON/CSV, ảnh, trace/log và phân tích nằm trong [BENCHMARK_REPORT.md](BENCHMARK_REPORT.md).

## Reflection

Qua bài lab, tôi nhận thấy readiness cần phản ánh trạng thái của dependency; số trung bình có thể che khuất tail latency; dashboard hạ tầng hoạt động tốt không đồng nghĩa với câu trả lời chính xác. Khi đo scaling, cần kiểm tra số replica thực tế vì Docker Compose run có thể thay đổi cấu hình scale.

## AI log

| Nội dung | Phần AI hỗ trợ | Review của học viên |
|---|---|---|
| Đọc đề, rules, checkpoint và rubric | Phân tích repository, lập danh sách CP0–CP8 | Đã review |
| Part 6 | Hỗ trợ triển khai env/auth/Redis/rate/cost/logging/health/Docker/deploy config | Đã review |
| Part 1/2/4/5 | Hỗ trợ chạy lệnh và thu thập kết quả thực tế | Đã review |
| Benchmark và evaluation | Chạy script gốc, hỗ trợ cải thiện KB, histogram và CI | Đã review |
| Observability | Hỗ trợ thu metrics, trace, log và xử lý lỗi cấu hình | Đã review |
| Báo cáo và reflection | Hỗ trợ soạn thảo từ code và số liệu thực tế | Đã review |
| Final Submission Audit | Hỗ trợ kiểm tra ảnh, cloud, checker 48/48, rubric và secrets | Đã bổ sung hai screenshot và review |

Grader và dataset giữ nguyên. AI hỗ trợ triển khai, kiểm thử và báo cáo; không commit/push.

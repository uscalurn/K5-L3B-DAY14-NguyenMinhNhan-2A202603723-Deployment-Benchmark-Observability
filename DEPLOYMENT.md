# Deployment Information

## 1. Trạng thái deployment

**Public URL:** [https://agent-production-7fa72dfb.up.railway.app](https://agent-production-7fa72dfb.up.railway.app)

Project `k5-day14-agent` trên Railway gồm Agent và Redis. Deployment `3fa6e802-2d62-482b-9d8e-88e62ed6feb1` có trạng thái SUCCESS. Sử dụng Free Trial với 5 USD credit tại thời điểm kiểm tra, không nâng cấp gói.

Agent được deploy từ [Part 6](06-lab-complete/app/main.py) bằng `--path-as-root`. Production readiness checker đạt **PASS 12/12, 44/44 checks** trên Python Linux POSIX trong Docker Desktop/WSL2, bao gồm kiểm tra public URL.

Bằng chứng: [Deployment metadata](evidence/cloud-deployment.json), [Production readiness](evidence/production-readiness-final.txt), [Cloud self-test](evidence/cloud-self-test.json).

## 2. Platform và cấu hình

- **Railway:** [railway.toml](06-lab-complete/railway.toml), Dockerfile multi-stage, healthcheck `/health`, lắng nghe `PORT`, kết nối Redis lúc runtime.
- **Render (phương án thay thế, chưa deploy):** [render.yaml](06-lab-complete/render.yaml), Blueprint với `rootDir: 06-lab-complete`. Dockerfile và context tương đối với rootDir. `REDIS_URL` sử dụng `sync: false` và cần nhập URL Redis khi cấu hình.

Tham khảo [Render Blueprint specification](https://render.com/docs/blueprint-spec#docker).

## 3. Các bước triển khai

Trong PowerShell tại thư mục gốc repository:

```powershell
npx.cmd --yes --package @railway/cli -- railway login
npx.cmd --yes --package @railway/cli -- railway whoami

$projectId = Read-Host 'Railway project ID'
$serviceName = Read-Host 'Agent service name'
npx.cmd --yes --package @railway/cli -- railway link --project $projectId --service $serviceName
npx.cmd --yes --package @railway/cli -- railway status
```

Cấu hình trên Railway Dashboard:

1. Sử dụng project và Redis service hiện có để tránh tạo trùng tài nguyên. Kiểm tra chi phí trước khi tạo mới.
2. Đặt `REDIS_URL` bằng variable reference tới Redis service, không dùng `localhost`.
3. Tạo API key ngẫu nhiên và đặt vào `AGENT_API_KEY`. Không lưu secret trong Git.
4. Thiết lập các environment variables ở mục 4.
5. Deploy thư mục Part 6 và tạo public domain:

```powershell
npx.cmd --yes --package @railway/cli -- railway up ./06-lab-complete --path-as-root --service $serviceName --environment production
npx.cmd --yes --package @railway/cli -- railway domain --service $serviceName
```

Tham khảo [Railway CLI](https://docs.railway.com/cli) và [Redis connection](https://docs.railway.com/databases/redis#connect).

## 4. Environment Variables

| Biến | Cấu hình cloud | Trạng thái |
|---|---|---|
| `PORT` | `8000`, bind `0.0.0.0`, domain target port 8000 | Đã xác minh |
| `ENVIRONMENT` | `production` | Đã xác minh |
| `AGENT_API_KEY` | Secret ngẫu nhiên, đặt qua stdin | Đã xác minh |
| `REDIS_URL` | `${{Redis.REDIS_URL}}` | Readiness 200 |
| `RATE_LIMIT_PER_MINUTE` | `10` | Đã xác minh |
| `DAILY_BUDGET_USD` | `1` | Đã xác minh |
| `LOG_LEVEL` | `INFO` | Đã xác minh |
| `PRICE_INPUT_PER_1K` | `0.00015` | Mặc định image |
| `PRICE_OUTPUT_PER_1K` | `0.0006` | Mặc định image |

`DAILY_BUDGET_USD` giới hạn chi phí LLM mô phỏng theo ngày UTC, không phải chi phí hạ tầng Railway.

## 5. Cloud self-test

Chạy trong Bash/WSL, nhập API key bằng prompt ẩn:

```bash
read -r -p 'Public BASE URL: ' BASE
read -r -s -p 'AGENT_API_KEY: ' AGENT_API_KEY; echo
export BASE AGENT_API_KEY

curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/health"
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/ready"
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" -H 'Content-Type: application/json' -d '{"question":"Hello"}'
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" -H 'Content-Type: application/json' -H "X-API-Key: $AGENT_API_KEY" -d '{"question":"Hello"}'
```

| Endpoint | HTTP status thực tế |
|---|---:|
| GET /health | 200 |
| GET /ready | 200 |
| POST /ask — không có API key | 401 |
| POST /ask — có API key hợp lệ | 200 |

Cả bốn self-test đều đạt, kể cả khi chạy lại trong lần kiểm tra cuối. Xem [output](evidence/cloud-self-test.txt) và [response JSON](evidence/cloud-self-test.json).

## 6. Screenshots

- [dashboard.png](screenshots/dashboard.png): Agent và Redis Online, domain khớp deployment.
- [running.png](screenshots/running.png): public `/ready` trả `ready: true`.
- [test.png](screenshots/test.png): đúng public URL và bốn HTTP status 200/200/401/200, không hiển thị API key.

CP6 đã đủ bằng chứng deployment và self-test. File `.tools/agent-key.txt` được Git ignore và không tracked/staged tại thời điểm audit. Giữ cloud service hoạt động để Lab Coach kiểm tra, theo dõi credit và dọn tài nguyên sau khi chấm nếu không còn sử dụng.

Việc sử dụng AI trong quá trình triển khai được ghi nhận trong AI log của [MISSION_ANSWERS.md](MISSION_ANSWERS.md).

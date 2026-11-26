# Deployment Information

## Public URL

https://agent-production-8ac38638.up.railway.app

## Platform

Railway: service `agent` (build từ `06-lab-complete/Dockerfile`, cấu hình `06-lab-complete/railway.toml`) và một database Redis trong cùng project.

Lệnh deploy, chạy ở gốc repo:

```powershell
railway up ./06-lab-complete --path-as-root --service agent
```

## Test Commands

Đặt biến trước (PowerShell). Key lấy từ tab Variables của Railway, không ghi vào repo.

```powershell
$BASE = "https://agent-production-8ac38638.up.railway.app"
$KEY = "<AGENT_API_KEY>"
'{"question":"Hello"}' | Out-File -Encoding ascii ask.json
curl.exe -sS -o NUL -w "%{http_code}`n" "$BASE/health"      # 200
curl.exe -sS -o NUL -w "%{http_code}`n" "$BASE/ready"       # 200
curl.exe -sS -o NUL -w "%{http_code}`n" -X POST "$BASE/ask" -H "Content-Type: application/json" --data-binary "@ask.json"                          # 401
curl.exe -sS -o NUL -w "%{http_code}`n" -X POST "$BASE/ask" -H "Content-Type: application/json" -H "X-API-Key: $KEY" --data-binary "@ask.json"    # 200
Remove-Item ask.json
```

Kết quả chạy ngày 2026-11-26:

```text
BASE=https://agent-production-8ac38638.up.railway.app
health 200
ready 200
ask no key 401
ask with key 200
```

Script chấm với URL này (`python check_production_ready.py --public-url ...`, WSL2): `PASS 12/12`, 44/44 checks, trong đó `GET /health` của URL public trả 200.

## Environment Variables Set

| Biến | Ghi chú |
|---|---|
| `PORT` | Railway tự cấp |
| `ENVIRONMENT` | `production` |
| `AGENT_API_KEY` | Secret, đặt trên Railway, không có trong code |
| `REDIS_URL` | Tham chiếu `${{Redis.REDIS_URL}}` |
| `RATE_LIMIT_PER_MINUTE` | `10` |
| `DAILY_BUDGET_USD` | `1.0` |

## Screenshots

- [Deployment dashboard](screenshots/dashboard.png)
- [Service running](screenshots/running.png)
- [Test results](screenshots/test.png)

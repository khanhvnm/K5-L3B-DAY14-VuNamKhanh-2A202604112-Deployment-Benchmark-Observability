"""
API Key authentication: header X-API-Key phải trùng AGENT_API_KEY.
Thiếu hoặc sai key → 401.
"""
import hmac

from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader

from app.config import settings

# auto_error=False: tự trả 401 thay vì để FastAPI trả 403
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def verify_api_key(api_key: str | None = Security(api_key_header)) -> str:
    """Dependency cho FastAPI — dùng trong /ask: Depends(verify_api_key)."""
    expected = settings.agent_api_key
    # compare_digest chống timing attack; AGENT_API_KEY rỗng thì từ chối tất cả
    if not api_key or not expected or not hmac.compare_digest(
            api_key.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Missing or invalid API key")
    return api_key

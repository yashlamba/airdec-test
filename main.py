"""Simple tenant client for AIRDEC workflows backend.

This app demonstrates how a tenant authenticates with the
AIRDEC backend using RS256 JWTs to create workflows.
"""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re

import httpx
import jwt
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, StreamingResponse

# ---------- Configuration ----------

TENANT_ID = "test-tenant"
BACKEND_URL = "http://localhost:8000"
PRIVATE_KEY_PATH = Path(__file__).parent / "private_key.pem"

app = FastAPI(title="AIRDEC Test Tenant")

# ---------- Helpers ----------

_STATUS_RE = re.compile(r"(PROCESSING|SUCCESS|ERROR|processing|success|error)")


def _load_private_key() -> str:
    """Load the tenant's RSA private key from disk."""
    if not PRIVATE_KEY_PATH.exists():
        raise RuntimeError(
            f"Private key not found at {PRIVATE_KEY_PATH}. "
            "Run: python generate_keys.py"
        )
    return PRIVATE_KEY_PATH.read_text()


def _create_jwt(workflow_id: str | None = None) -> str:
    """Create a signed JWT for this tenant.

    Args:
        workflow_id: Optional workflow ID to scope the token to.
    """
    private_key = _load_private_key()
    payload = {
        "iss": TENANT_ID,
        "exp": datetime.now(timezone.utc) + timedelta(hours=1),
    }
    if workflow_id:
        payload["workflow_id"] = workflow_id
    return jwt.encode(payload, private_key, algorithm="RS256", headers={"kid": "test-key-1"})

def _sse_data(data: dict) -> str:
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


def _extract_statuses(text: str) -> tuple[list[str], str]:
    """Extract workflow status tokens from a streaming text buffer.

    Supports both:
      - raw concatenated tokens (e.g. 'PROCESSINGPROCESSINGSUCCESS')
      - proper SSE payloads containing those tokens
    """
    if not text:
        return ([], "")

    statuses: list[str] = []
    last_end = 0
    for match in _STATUS_RE.finditer(text):
        statuses.append(match.group(1).upper())
        last_end = match.end()
    remainder = text[last_end:] if last_end else text
    # Keep a small tail for partial-token overlap across chunks.
    if len(remainder) > 32:
        remainder = remainder[-32:]
    return (statuses, remainder)


# ---------- Routes ----------


@app.get("/", response_class=HTMLResponse)
async def index():
    """Serve the upload page."""
    html = Path(__file__).parent / "templates" / "index.html"
    return HTMLResponse(html.read_text())


from pydantic import BaseModel

class CreateRequest(BaseModel):
    url: str

@app.post("/create")
async def create_workflow(body: CreateRequest):
    """Create a workflow on the AIRDEC backend using a PDF URL.

    Returns the workflow ID plus a short-lived, workflow-scoped
    token that the frontend can use to stream results directly.
    """
    if not body.url or not body.url.startswith("http"):
        raise HTTPException(status_code=400, detail="Must provide a valid HTTP URL")

    token = _create_jwt()

    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(
                f"{BACKEND_URL}/workflows/",
                json={"url": body.url},
                headers={"Authorization": f"Bearer {token}"},
                timeout=10.0,
            )
            response.raise_for_status()
            data = response.json()
        except httpx.ConnectError:
            raise HTTPException(
                status_code=502,
                detail=f"Cannot connect to backend at {BACKEND_URL}",
            )
        except httpx.HTTPStatusError as e:
            raise HTTPException(
                status_code=e.response.status_code,
                detail=e.response.json().get("detail", "Backend error"),
            )

    workflow_id = data["public_id"]

    # Create a short-lived, workflow-scoped token for the frontend
    stream_token = _create_jwt(workflow_id=workflow_id)

    return {
        "workflow_id": workflow_id,
        "status": data["status"],
        # Proxy stream through this app to avoid CORS issues and to normalize SSE formatting.
        "stream_url": f"/workflows/{workflow_id}/stream",
    }


@app.get("/workflows/{workflow_id}")
async def get_workflow(workflow_id: str):
    """Fetch a workflow from the AIRDEC backend using a scoped token."""
    token = _create_jwt(workflow_id=workflow_id)

    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(
                f"{BACKEND_URL}/workflows/{workflow_id}",
                headers={"Authorization": f"Bearer {token}"},
                timeout=10.0,
            )
            response.raise_for_status()
            data = response.json()
        except httpx.ConnectError:
            raise HTTPException(
                status_code=502,
                detail=f"Cannot connect to backend at {BACKEND_URL}",
            )
        except httpx.HTTPStatusError as e:
            raise HTTPException(
                status_code=e.response.status_code,
                detail=e.response.json().get("detail", "Backend error"),
            )

    return data


@app.get("/workflows/{workflow_id}/stream")
async def stream_workflow(request: Request, workflow_id: str):
    """Proxy backend workflow streaming as proper SSE (same-origin for the browser)."""

    async def event_gen():
        token = _create_jwt(workflow_id=workflow_id)
        url = f"{BACKEND_URL}/workflows/{workflow_id}/stream"

        buffer = ""
        async with httpx.AsyncClient(timeout=None) as client:
            try:
                async with client.stream(
                    "GET",
                    url,
                    params={"token": token},
                    headers={"Accept": "text/event-stream"},
                ) as response:
                    response.raise_for_status()

                    async for chunk in response.aiter_text():
                        if await request.is_disconnected():
                            return

                        statuses, remainder = _extract_statuses(buffer + chunk)
                        buffer = remainder

                        for status in statuses:
                            yield _sse_data({"status": status})
                            if status in {"SUCCESS", "ERROR"}:
                                return
            except httpx.HTTPError as e:
                yield _sse_data({"status": "ERROR", "error": str(e)})

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )

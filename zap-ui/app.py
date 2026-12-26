import asyncio
import os
import secrets
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Literal
from urllib.parse import urlparse

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel

ZAP_API_URL = os.getenv("ZAP_API_URL", "http://127.0.0.1:8080").rstrip("/")
UI_USER = os.getenv("ZAP_UI_USER", "").strip()
UI_PASSWORD = os.getenv("ZAP_UI_PASSWORD", "").strip()
REPORTS_DIR = Path("/tmp/zap-reports")
REPORTS_DIR.mkdir(parents=True, exist_ok=True)
STATIC_DIR = Path(__file__).parent

app = FastAPI(title="OWASP ZAP Web Scanner")
security = HTTPBasic(auto_error=False)
SCANS: Dict[str, dict] = {}


DEFAULT_POLICIES = [
    "Default Policy",
    "API",
    "Dev CICD",
    "Dev Full",
    "Dev Standard",
    "Pen Test",
    "QA CICD",
    "QA Full",
    "QA Standard",
    "Sequence",
]


class ScanRequest(BaseModel):
    url: str
    mode: Literal["baseline", "full"] = "baseline"
    scan_policy: str = "Default Policy"
    use_ajax_spider: bool = False


def verify_auth(credentials: HTTPBasicCredentials = Depends(security)) -> None:
    if not UI_USER or not UI_PASSWORD:
        return
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Basic"},
        )
    valid_user = secrets.compare_digest(credentials.username, UI_USER)
    valid_pass = secrets.compare_digest(credentials.password, UI_PASSWORD)
    if not (valid_user and valid_pass):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Basic"},
        )


def validate_target_url(raw_url: str) -> str:
    url = raw_url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(status_code=400, detail="Enter a valid http:// or https:// URL.")
    return url


async def zap_get(
    client: httpx.AsyncClient,
    path: str,
    params: dict | None = None,
    timeout: float = 60.0,
    retries: int = 6,
) -> httpx.Response:
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            resp = await client.get(f"{ZAP_API_URL}{path}", params=params, timeout=timeout)
            resp.raise_for_status()
            return resp
        except (httpx.RequestError, httpx.HTTPStatusError) as exc:
            last_exc = exc
            if attempt < retries - 1:
                await asyncio.sleep(3)
    assert last_exc is not None
    raise last_exc


async def run_zap_scan(
    scan_id: str,
    target_url: str,
    mode: str,
    scan_policy: str,
    use_ajax_spider: bool,
) -> None:
    scan = SCANS[scan_id]
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            # Start fresh session so each scan report only contains the requested target
            scan["phase"] = "Initializing ZAP session"
            await zap_get(client, "/JSON/core/action/newSession/", params={"overwrite": "true"})

            # 1. Traditional Spider
            scan["phase"] = "Running traditional spider"
            resp = await zap_get(
                client,
                "/JSON/spider/action/scan/",
                params={"url": target_url, "maxChildren": "0", "recurse": "true"},
            )
            spider_id = resp.json().get("scan")

            while True:
                st = await zap_get(client, "/JSON/spider/view/status/", params={"scanId": spider_id})
                pct = int(st.json().get("status", 0))
                scan["progress"] = pct if (mode == "baseline" and not use_ajax_spider) else int(pct * 0.3)
                if pct >= 100:
                    break
                await asyncio.sleep(2)

            # 1b. Optional Modern (AJAX) Spider
            if use_ajax_spider:
                scan["phase"] = "Running modern (AJAX) spider"
                await zap_get(
                    client,
                    "/JSON/ajaxSpider/action/scan/",
                    params={"url": target_url, "inScope": "false"},
                )
                for _ in range(90):
                    aj = await zap_get(client, "/JSON/ajaxSpider/view/status/")
                    if aj.json().get("status", "").lower() == "stopped":
                        break
                    await asyncio.sleep(2)
                scan["progress"] = 45 if mode == "full" else 90

            # 2. Passive scan queue
            scan["phase"] = "Running passive checks"
            while True:
                ps = await zap_get(client, "/JSON/pscan/view/recordsToScan/")
                remaining = int(ps.json().get("recordsToScan", 0))
                if remaining <= 0:
                    break
                await asyncio.sleep(2)

            # 3. Optional Active scan with chosen Scan Policy
            if mode == "full":
                scan["phase"] = f"Active scan ({scan_policy})"
                as_params = {"url": target_url, "recurse": "true"}
                if scan_policy:
                    as_params["scanPolicyName"] = scan_policy
                as_resp = await zap_get(client, "/JSON/ascan/action/scan/", params=as_params)
                ascan_id = as_resp.json().get("scan")
                while True:
                    st = await zap_get(client, "/JSON/ascan/view/status/", params={"scanId": ascan_id})
                    pct = int(st.json().get("status", 0))
                    scan["progress"] = 45 + int(pct * 0.5)
                    if pct >= 100:
                        break
                    await asyncio.sleep(3)

            # 4. Generate HTML & JSON reports
            scan["phase"] = "Generating report"
            scan["progress"] = 98
            html_resp = await zap_get(client, "/OTHER/core/other/htmlreport/", timeout=120.0)
            report_path = REPORTS_DIR / f"{scan_id}.html"
            report_path.write_text(html_resp.text, encoding="utf-8")

            alerts_resp = await zap_get(
                client,
                "/JSON/core/view/alerts/",
                params={"baseurl": target_url, "start": "0", "count": "5000"},
                timeout=60.0,
            )
            alerts = alerts_resp.json().get("alerts", [])
            (REPORTS_DIR / f"{scan_id}.json").write_text(alerts_resp.text, encoding="utf-8")

            counts = {"High": 0, "Medium": 0, "Low": 0, "Informational": 0}
            for alert in alerts:
                risk = alert.get("risk", "Informational")
                counts[risk] = counts.get(risk, 0) + 1

            scan["summary"] = counts
            scan["total_alerts"] = len(alerts)
            scan["progress"] = 100
            scan["phase"] = "Completed"
            scan["status"] = "completed"
            scan["finished_at"] = datetime.now(timezone.utc).isoformat()
    except Exception as exc:
        scan["status"] = "failed"
        scan["phase"] = "Failed"
        scan["error"] = str(exc)
        scan["finished_at"] = datetime.now(timezone.utc).isoformat()


@app.get("/", response_class=HTMLResponse, dependencies=[Depends(verify_auth)])
async def index() -> HTMLResponse:
    return HTMLResponse((STATIC_DIR / "index.html").read_text(encoding="utf-8"))


@app.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok"}


@app.get("/api/policies", dependencies=[Depends(verify_auth)])
async def list_policies() -> list[str]:
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{ZAP_API_URL}/JSON/ascan/view/scanPolicyNames/")
            if resp.status_code == 200:
                names = resp.json().get("scanPolicyNames", [])
                if names:
                    return names
    except Exception:
        pass
    return DEFAULT_POLICIES


@app.post("/api/scans", dependencies=[Depends(verify_auth)])
async def start_scan(payload: ScanRequest) -> dict:
    target_url = validate_target_url(payload.url)
    scan_id = uuid.uuid4().hex[:10]
    SCANS[scan_id] = {
        "id": scan_id,
        "url": target_url,
        "mode": payload.mode,
        "scan_policy": payload.scan_policy if payload.mode == "full" else "Passive Only",
        "use_ajax_spider": payload.use_ajax_spider,
        "status": "running",
        "phase": "Queued",
        "progress": 0,
        "summary": {"High": 0, "Medium": 0, "Low": 0, "Informational": 0},
        "total_alerts": 0,
        "error": None,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "finished_at": None,
    }
    asyncio.create_task(
        run_zap_scan(scan_id, target_url, payload.mode, payload.scan_policy, payload.use_ajax_spider)
    )
    return SCANS[scan_id]


@app.get("/api/scans", dependencies=[Depends(verify_auth)])
async def list_scans() -> list:
    return list(reversed(list(SCANS.values())))


@app.get("/api/scans/{scan_id}", dependencies=[Depends(verify_auth)])
async def get_scan(scan_id: str) -> dict:
    if scan_id not in SCANS:
        raise HTTPException(status_code=404, detail="Scan not found")
    return SCANS[scan_id]


@app.get("/api/scans/{scan_id}/report.html", dependencies=[Depends(verify_auth)])
async def get_html_report(scan_id: str, download: int = Query(0)):
    report_path = REPORTS_DIR / f"{scan_id}.html"
    if not report_path.exists():
        raise HTTPException(status_code=404, detail="Report not ready")
    if download:
        return FileResponse(report_path, media_type="text/html", filename=f"zap-report-{scan_id}.html")
    return HTMLResponse(report_path.read_text(encoding="utf-8"))


@app.get("/api/scans/{scan_id}/alerts.json", dependencies=[Depends(verify_auth)])
async def get_json_report(scan_id: str):
    json_path = REPORTS_DIR / f"{scan_id}.json"
    if not json_path.exists():
        raise HTTPException(status_code=404, detail="JSON report not ready")
    return FileResponse(json_path, media_type="application/json", filename=f"zap-alerts-{scan_id}.json")

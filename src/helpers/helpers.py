from dateutil import parser as dtparser
from datetime import datetime, timedelta, timezone
import re
from config import *
import json
from dateutil import tz
import logging
from time import perf_counter

logger = logging.getLogger("mcp.tools.helpers")
logger.info("Helpers module loaded.")

def iso_to_local_label(iso_str: str, fmt: str = "%H:%M") -> str:
    """
    Đổi chuỗi ISO (thường là UTC) sang nhãn giờ địa phương theo LOCAL_TZ.
    fmt mặc định HH:MM; đổi thành "%H:%M:%S" nếu muốn có giây.
    """
    try:
        dt = dtparser.isoparse(iso_str)
        return dt.astimezone(tz.gettz(LOCAL_TZ)).strftime(fmt)
    except Exception:
        return iso_str

def parse_time_dt(s: str):
    """Trả về datetime có tz (nếu thiếu tz => LOCAL_TZ)."""
    if not s:
        raise ValueError("Thiếu tham số thời gian")
    d = dtparser.parse(s)
    if d.tzinfo is None:
        d = d.replace(tzinfo=tz.gettz(LOCAL_TZ))
    return d

def interval_to_timedelta(interval: str) -> timedelta:
    """
    Chuyển '30s' | '2m' | '1h' | '1d' => timedelta tương ứng.
    """
    m = re.fullmatch(r"\s*(\d+)\s*([smhd])\s*", interval)
    if not m:
        raise ValueError(f"Interval không hợp lệ: {interval}")
    n = int(m.group(1))
    unit = m.group(2)
    if unit == "s": return timedelta(seconds=n)
    if unit == "m": return timedelta(minutes=n)
    if unit == "h": return timedelta(hours=n)
    if unit == "d": return timedelta(days=n)
    raise ValueError(f"Unit không hỗ trợ: {unit}")

def floor_to_interval(dt_obj: datetime, step: timedelta) -> datetime:
    """
    Căn dt_obj xuống bội số gần nhất của step (tính theo UTC để ổn định).
    """
    dt_utc = dt_obj.astimezone(timezone.utc)
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    delta = dt_utc - epoch
    step_ms = int(step.total_seconds() * 1000)
    t_ms = int(delta.total_seconds() * 1000)
    floored_ms = (t_ms // step_ms) * step_ms
    floored_utc = epoch + timedelta(milliseconds=floored_ms)
    return floored_utc.astimezone(dt_obj.tzinfo)

def tz_offset_str(tz_name: str) -> str:
    """'+07:00'… cho ES 7.x (ổn định hơn tên IANA trong agg)."""
    ref = datetime.now(timezone.utc)
    local = ref.astimezone(tz.gettz(tz_name))
    off = local.utcoffset() or timedelta(0)
    total_min = int(off.total_seconds() // 60)
    sign = "+" if total_min >= 0 else "-"
    total_min = abs(total_min)
    return f"{sign}{total_min//60:02d}:{total_min%60:02d}"

def parse_time(s: str) -> str:
    """
    Parse thời gian 'tự nhiên' → ISO 8601 có timezone.
    Nếu thiếu TZ, mặc định Asia/Bangkok.
    """
    if not s:
        raise ValueError("Thiếu tham số thời gian")
    dt = dtparser.parse(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz.gettz(LOCAL_TZ))
    return dt.isoformat()

def es_post(path: str, body: dict, index: str | None = None) -> dict:
    url = f"{ES_URL}/{index}{path}" if index else f"{ES_URL}{path}"
    start = perf_counter()
    resp = session.post(url, data=json.dumps(body), timeout=30)
    rtt_ms = (perf_counter() - start) * 1000.0
    if resp.status_code >= 400:
        logger.error(
            "ES POST failed %s status=%s rtt_ms=%.1f",
            url,
            resp.status_code,
            rtt_ms,
        )
        raise RuntimeError(f"Elasticsearch error {resp.status_code}: {resp.text}")
    data = resp.json()
    es_took = data.get("took")
    logger.info(
        "ES POST %s size=%s keys=%s took_ms=%s rtt_ms=%.1f",
        url,
        body.get("size"),
        list(body.keys())[:6],
        es_took,
        rtt_ms,
    )
    return data

def es_get(path: str) -> dict:
    url = f"{ES_URL}{path}"
    start = perf_counter()
    resp = session.get(url, timeout=30)
    rtt_ms = (perf_counter() - start) * 1000.0
    if resp.status_code >= 400:
        logger.error(
            "ES GET failed %s status=%s rtt_ms=%.1f",
            url,
            resp.status_code,
            rtt_ms,
        )
        raise RuntimeError(f"Elasticsearch error {resp.status_code}: {resp.text}")
    logger.info("ES GET %s rtt_ms=%.1f", url, rtt_ms)
    return resp.json()


def es_msearch(pairs: list[tuple[dict, dict]], index: str | None = None) -> dict:
    """
    Execute a single _msearch request with NDJSON payload.

    pairs: list of (header, body) dicts per msearch spec.
    index: optional index to scope the msearch to.
    """
    # Build NDJSON payload
    lines = []
    for header, body in pairs:
        lines.append(json.dumps(header or {}))
        lines.append(json.dumps(body or {}))
    ndjson = "\n".join(lines) + "\n"

    url = f"{ES_URL}/{index}/_msearch" if index else f"{ES_URL}/_msearch"
    start = perf_counter()
    resp = session.post(url, data=ndjson, headers={"Content-Type": "application/x-ndjson"}, timeout=30)
    rtt_ms = (perf_counter() - start) * 1000.0
    if resp.status_code >= 400:
        logger.error("ES MSEARCH failed %s status=%s rtt_ms=%.1f", url, resp.status_code, rtt_ms)
        raise RuntimeError(f"Elasticsearch error {resp.status_code}: {resp.text}")
    data = resp.json()
    logger.info("ES MSEARCH %s pairs=%d rtt_ms=%.1f", url, len(pairs), rtt_ms)
    data.setdefault("_metrics", {})["rtt_ms"] = rtt_ms
    return data

def build_time_range(start_iso: str, end_iso: str) -> dict:
    # end exclusive: lt thay cho lte
    return {"range": {ES_TIME_FIELD: {"gte": start_iso, "lt": end_iso}}}

def build_query(start_iso: str, end_iso: str, user_query: str | None) -> dict:
    must = [build_time_range(start_iso, end_iso)]
    if user_query and user_query.strip():
        must.append({"query_string": {"query": user_query}})
    return {"bool": {"must": must}}

def clamp_int(x: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, x))


def format_visualization_response(
    status: str = "ok",
    info: str = "",
    data: list = None,
    raw: list = None,
    metadata: dict = None
) -> dict:
    """
    Format response theo chuẩn chung cho tất cả visualization tools
    
    Args:
        status: "ok" hoặc "nok"
        info: Thông tin mô tả hoặc lỗi
        data: List các base64 images
        raw: List các dict với format {label, x, y}
        metadata: Additional metadata (optional)
    
    Returns:
        Dict với format chuẩn
    """
    response = {
        "status": status,
        "info": info,
        "data": data or [],
        "raw": raw or []
    }
    
    if metadata:
        response["metadata"] = metadata
    
    return response


def normalize_time_range(
    start_time: str,
    end_time: str,
    local_tz: str,
    default_minutes: int = 30,
    max_days: int = 3,
):
    """
    Chuẩn hóa tham số thời gian linh hoạt thành một khoảng cụ thể.

    - Kiểm tra thời gian nằm trong `max_days` tính từ hiện tại (theo `local_tz`).
    - Nếu thiếu một hoặc cả hai đầu vào, mặc định dùng `default_minutes` gần nhất.
    - Trả về (ok, payload). Khi ok=False, payload là dict lỗi; khi ok=True,
      payload gồm `s_dt`, `e_dt`, `s_iso`, `e_iso`, `now_local`.
    """
    from datetime import datetime, timedelta
    from dateutil import tz as _tz

    now_local = datetime.now(_tz.gettz(local_tz))
    max_delta = timedelta(days=max_days)

    def _is_far(tstr: str) -> bool:
        if not tstr or not tstr.strip():
            return False
        try:
            t = parse_time_dt(tstr.strip())
        except Exception:
            return True
        return abs(now_local - t) > max_delta

    if _is_far(start_time):
        return False, {
            "error": True,
            "message": "Vui lòng chọn khoảng thời gian trong 3 ngày gần nhất (start_time quá xa).",
            "now_local": now_local.isoformat(),
            "received_start_time": start_time,
        }

    if _is_far(end_time):
        return False, {
            "error": True,
            "message": "Vui lòng chọn khoảng thời gian trong 3 ngày gần nhất (end_time quá xa).",
            "now_local": now_local.isoformat(),
            "received_end_time": end_time,
        }

    if not (start_time or end_time):
        e_dt = now_local
        s_dt = e_dt - timedelta(minutes=default_minutes)
    elif start_time and not end_time:
        s_dt = parse_time_dt(start_time.strip())
        e_dt = now_local
    elif end_time and not start_time:
        e_dt = parse_time_dt(end_time.strip())
        s_dt = e_dt - timedelta(minutes=default_minutes)
    else:
        s_dt = parse_time_dt(start_time.strip())
        e_dt = parse_time_dt(end_time.strip())

    if s_dt > e_dt:
        s_dt, e_dt = e_dt, s_dt

    return True, {
        "s_dt": s_dt,
        "e_dt": e_dt,
        "s_iso": s_dt.isoformat(),
        "e_iso": e_dt.isoformat(),
        "now_local": now_local,
    }

import json
import sys
import os
from pathlib import Path

# Add src directory to path for imports to work
_src_dir = Path(__file__).parent.parent
if str(_src_dir) not in sys.path:
    sys.path.insert(0, str(_src_dir))

from config import *
from helpers.helpers import (
    parse_time_dt,
    es_post,
    es_msearch,
    clamp_int,
    normalize_time_range,
)
from helpers.diff_checker import find_similar_strings, check_index_exists
from helpers.filter_sensitive import mask_sensitive
import logging
from time import perf_counter

logger = logging.getLogger("mcp.tools.es_logs")
logger.info("Đã tải module log Elasticsearch (Logs).")

# ---- Shared utilities in this module to avoid duplication ----

DEFAULT_FIELDS = [
    ES_TIME_FIELD,
    "message",
    "module_code",
    "group_module_code",
    "host.name",
    "log.file.path",
    "services_code.ip_server_app",
]


def _build_fields(extra_fields: str) -> list[str]:
    extra = [f.strip() for f in (extra_fields or "").split(",") if f.strip()]
    # Preserve order and uniqueness
    return list(dict.fromkeys(DEFAULT_FIELDS + extra))


def _get_by_path(obj: dict, path: str):
    cur = obj
    for key in path.split("."):
        if not isinstance(cur, dict) or key not in cur:
            return None
        cur = cur[key]
    return cur


def _pack_hit(hit: dict, fields: list[str]) -> dict:
    src = hit.get("_source", {}) or {}
    row = {"time": src.get(ES_TIME_FIELD), "id": hit.get("_id")}
    for f in fields:
        if f == ES_TIME_FIELD:
            continue
        value = _get_by_path(src, f)
        if f == "message" and value and isinstance(value, str):
            value = mask_sensitive(value)
        row[f] = value
    return row


def _normalize_index_or_error(index_pattern: str):
    if not index_pattern:
        return False, {"error": True, "message": "Thiếu tham số index_pattern."}
    if not check_index_exists(ES_URL, index_pattern):
        raw = index_pattern[:-1] if index_pattern.endswith("*") else index_pattern.strip()
        suggestions = find_similar_strings(raw, INDEX_PATTERN)
        if len(suggestions) == 1:
            index_pattern = suggestions[0]
        else:
            return (
                False,
                {
                    "error": True,
                    "message": f"Không tìm thấy index pattern '{raw}' trong Elasticsearch.",
                    "suggestions": suggestions[:10] or ["Không có gợi ý phù hợp."],
                },
            )
    if not index_pattern.endswith("*"):
        index_pattern = index_pattern.strip() + "*"
    return True, index_pattern

# --- REPLACE build_query ---
def build_query(start_iso: str, end_iso: str, user_query: str | None) -> dict:
    """
    Truy vấn trong filter context để bỏ scoring (nhanh hơn).
    Dùng simple_query_string để an toàn với input người dùng.
    """
    filters = [
        {"range": {ES_TIME_FIELD: {"gte": start_iso, "lt": end_iso}}}
    ]
    uq = (user_query or "").strip()
    if uq:
        filters.append({
            "simple_query_string": {
                "query": uq,
                "default_operator": "and",
                "analyze_wildcard": True,
                "lenient": True,
                "flags": "ALL"
                # có thể thêm "fields": ["message^2", "log.level.keyword", "kubernetes.pod.name"]
            }
        })
    return {"bool": {"filter": filters}}


# --- REPLACE view_logs_detail ---
def view_logs_detail(
    start_time: str = "",
    end_time: str = "",
    index_pattern: str = "",
    query: str = "",
    offset: int = 0,
    limit: int = 5,
    extra_fields: str = "",
) -> str:
    """
    Trả về một bảng log chi tiết nhỏ trong khoảng thời gian chỉ định.

    Tham số
    - start_time (str, default=""): Thời gian bắt đầu (ISO 8601 hoặc rỗng → mặc định 15 phút gần nhất).
    - end_time   (str, default=""): Thời gian kết thúc (ISO 8601; end-exclusive nếu dùng range).
    - index_pattern (str): Index pattern cần truy vấn (có thể được hiểu như "tên hệ thống", "hệ thống" từ người dùng).
    - query (str, default=""): Truy vấn người dùng (simple/query-string); để rỗng nếu không lọc nội dung.
    - offset (int, default=0): Bỏ qua N log đầu (phân trang). 0 → lấy từ đầu.
    - limit  (int, default=5): Số log cần lấy (1–100).
    - extra_fields (str, default=""): Danh sách field bổ sung, phân tách bằng dấu phẩy. Trường mặc định luôn gồm ES_TIME_FIELD, message, module_code, group_module_code, host.name, log.file.path, services_code.ip_server_app. (message được mask thông tin nhạy cảm.)

    Dùng khi nào
    - Khi người dùng hỏi một số câu: "Hiển thị log trong khoảng thời gian A", "Xem log tại thời điểm X", "Cho tôi thấy các log liên quan đến sự kiện Z trong khoảng thời gian này", v.v.
    - Sau khi người dùng vừa chạy xong tool vẽ biểu đồ log theo thời gian và muốn xem chi tiết log trong một khoảng thời gian cụ thể.
    - Cần **xem nhanh 5–10 log đầu** trong một cửa sổ thời gian (điều tra sự cố, so khớp truy vấn).
    - Muốn phân trang đơn giản bằng `offset/limit` và thứ tự ổn định theo `@timestamp` + `_id`.

    Hiển thị cho người dùng:
    - Bảng dữ liệu được format từ json trả về. Hiển thị đúng số lượng hàng và cột, không bị thừa ra ngoài.
    - Các tham số được sử dụng để chạy tool (index_pattern, query, start_time, end_time, offset, limit, extra_fields).
    - Tất cả tham số được sử dụng để chạy tool (kể cả tham số mặc định hoặc rỗng) <Các tham số nằm trong parameters>.
    - Metadata kèm theo (metrics).

"""
    logger.info("Gọi view_logs_detail với start=%s end=%s index=%s query=%s offset=%s limit=%s",
        start_time,
        end_time,
        index_pattern,
        (query or "").strip()[:120],
        offset,
        limit,
    )
    tool_start = perf_counter()

    ok, tinfo = normalize_time_range(start_time, end_time, LOCAL_TZ, default_minutes=15, max_days=3)
    if not ok:
        return json.dumps(tinfo, ensure_ascii=False)
    s_iso = tinfo["s_iso"]
    e_iso = tinfo["e_iso"]
    start_time = s_iso
    end_time = e_iso

    ok, norm = _normalize_index_or_error(index_pattern)
    if not ok:
        return json.dumps(norm, ensure_ascii=False)
    index_pattern = norm

    fields = _build_fields(extra_fields)

    offset = max(0, int(offset))
    limit = clamp_int(int(limit), 1, 100)

    # body tối ưu: filter context + không đếm tổng để nhanh
    body = {
        "query": build_query(s_iso, e_iso, query),
        "from": offset,
        "size": limit,
        "sort": [
            {ES_TIME_FIELD: {"order": "asc", "unmapped_type": "date"}},
            {"_id": "asc"}  # tie-breaker để phân trang ổn định
        ],
        "_source": {"includes": fields},
        "track_total_hits": False,     # không đếm tổng để tránh chậm trên 10M logs
        "timeout": "10s",
    }
    # Page đầu: cho phép dừng sớm để tăng tốc (ES có thể dừng sau khi đủ mỗi shard)
    if offset == 0:
        body["terminate_after"] = limit

    es_start = perf_counter()
    # Không yêu cầu hits.total nữa để giảm payload; vẫn lấy took
    fp = "hits.hits._id,hits.hits._source,took"
    res = es_post(f"/_search?filter_path={fp}", body, index_pattern)
    es_rtt_ms = (perf_counter() - es_start) * 1000.0
    es_took_ms = res.get("took")

    hits = res.get("hits", {}).get("hits", []) or []

    items = []
    for h in hits:
        items.append(_pack_hit(h, fields))

    tool_ms = (perf_counter() - tool_start) * 1000.0
    logger.info(
        "Hoàn thành view_logs_detail khoảng=[%s,%s) index=%s returned=%s tool_ms=%.1f es_took_ms=%s es_rtt_ms=%.1f",
        s_iso,
        e_iso,
        index_pattern,
        len(items),
        tool_ms,
        es_took_ms,
        es_rtt_ms,
    )

    return json.dumps(
        {
            # "index": index_pattern,
            # "time_field": ES_TIME_FIELD,
            # "start": s_iso,
            # "end": e_iso,
            # "end_exclusive": True,
            # "query": query,
            # "offset": offset,
            # "limit": limit,
            "fields": ["time", "id"] + [f for f in fields if f != ES_TIME_FIELD],
            # "returned_count": len(items),
            "items": items,
            "parameters": {
                "start_time": start_time,
                "end_time": end_time,
                "index_pattern": index_pattern,
                "query": query,
                "offset": offset,
                "limit": limit,
                "extra_fields": extra_fields,
            },
            "metrics": {
                "tool_ms": round(tool_ms, 1),
                "es": {"took_ms": es_took_ms, "rtt_ms": round(es_rtt_ms, 1)},
            },
            "total_tool_ms": round(tool_ms, 1),
        },
        ensure_ascii=False,
    )


# print(view_logs_detail(
#     start_time="2025-10-19T14:00:00",
#     end_time="2025-10-21T15:00:00",
#     index_pattern="log*",
#     query="",
#     offset=0,
#     limit=10,
# ))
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
    build_query,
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


def get_surrounding_logs(
    log_id: str,
    before: int = 3,
    after: int = 3,
    extra_fields: str = "",
) -> str:
    """
    Lấy các log liền kề (trước/sau) quanh một document trung tâm theo `_id`, trả về theo thứ tự thời gian tăng dần: [before..., CENTER, after...].

    Tham số
    - log_id (str): _id của log trung tâm.
    - before (int, default=3): Số log trước CENTER (>=1).
    - after  (int, default=3): Số log sau CENTER (>=1).
    - extra_fields (str, default=""): Các field bổ sung, phân tách bằng dấu phẩy.

    Dùng khi nào
    - Cần ngữ cảnh ngay trước/sau một log để điều tra sự cố/truy vết.
    - Khi người dùng hỏi một số câu như "Hiển thị các log xung quanh log có id=XYZ", "Xem log trước và sau log này", "Cho tôi thấy các log liên quan đến log id=ABC", v.v.

    Hiển thị:
    - Bảng dữ liệu được format từ json trả về. Hiển thị đúng số lượng hàng và cột, không bị thừa ra ngoài.
    - Các tham số được sử dụng để chạy tool (log_id, before, after, extra_fields) <Các tham số nằm trong trường parameters>.
    - Metadata kèm theo (metrics).
"""
    logger.info("Gọi get_surrounding_logs với id=%s before=%s after=%s", log_id, before, after)
    tool_start = perf_counter()
    # use shared pack helpers

    # Find the document by id across available indices (ignore unavailable)
    body_find = {
        "size": 1,
        "_source": True,
        "query": {"ids": {"values": [log_id]}},
    }

    try:
        es_find_start = perf_counter()
        res_find = es_post(
            "/_search?ignore_unavailable=true&allow_no_indices=true&filter_path=took,hits.hits._id,hits.hits._source",
            body_find,
        )
        es_find_rtt_ms = (perf_counter() - es_find_start) * 1000.0
        es_find_took_ms = res_find.get("took")
        hits = res_find.get("hits", {}).get("hits", []) or []
        if hits:
            doc = hits[0]
            real_index = doc.get("_index")
        else:
            return json.dumps({"error": True, "message": f"Không tìm thấy document id={log_id}"}, ensure_ascii=False)
    except Exception:
        return json.dumps({"error": True, "message": f"Không tìm thấy document id={log_id}"}, ensure_ascii=False)

    src = doc.get("_source", {}) or {}
    ts = src.get(ES_TIME_FIELD)
    if not ts:
        return json.dumps(
            {"error": True, "message": f"Document id={log_id} (index={real_index}) thiếu trường {ES_TIME_FIELD}"},
            ensure_ascii=False,
        )

    fields = _build_fields(extra_fields)

    body_before = {
        "size": max(0, int(before)),
        "sort": [{ES_TIME_FIELD: "desc"}],
        "_source": {"includes": fields},
        "query": {"range": {ES_TIME_FIELD: {"lt": ts}}},
    }
    body_after = {
        "size": max(0, int(after)),
        "sort": [{ES_TIME_FIELD: "asc"}],
        "_source": {"includes": fields},
        "query": {"range": {ES_TIME_FIELD: {"gt": ts}}},
    }

    # Single _msearch call for both before and after
    es_msearch_start = perf_counter()
    mres = es_msearch([({}, body_before), ({}, body_after)], index=real_index)
    es_msearch_rtt_ms = (perf_counter() - es_msearch_start) * 1000.0

    responses = mres.get("responses") or []
    res_before = responses[0] if len(responses) > 0 else {"hits": {"hits": []}}
    res_after = responses[1] if len(responses) > 1 else {"hits": {"hits": []}}

    es_before_took_ms = res_before.get("took")
    es_after_took_ms = res_after.get("took")

    hits_before = res_before.get("hits", {}).get("hits", [])
    hits_after = res_after.get("hits", {}).get("hits", [])

    before_rows = [_pack_hit(h, fields) for h in reversed(hits_before)]
    center_row = _pack_hit(doc, fields)
    after_rows = [_pack_hit(h, fields) for h in hits_after]

    tool_ms = (perf_counter() - tool_start) * 1000.0
    logger.info(
        "Hoàn thành get_surrounding_logs id=%s index=%s tool_ms=%.1f find_ms=%s/%.1f msearch_rtt_ms=%.1f before_took=%s after_took=%s",
        log_id,
        real_index,
        tool_ms,
        es_find_took_ms,
        es_find_rtt_ms,
        es_msearch_rtt_ms,
        es_before_took_ms,
        es_after_took_ms,
    )

    return json.dumps(
        {
            # "resolved_index": real_index,
            # "log_id": log_id,
            # "timestamp": ts,
            "fields": ["time", "id"] + [f for f in fields if f != ES_TIME_FIELD],
            "surrounding": before_rows + [center_row] + after_rows,
            # "metrics": {
            #     "tool_ms": round(tool_ms, 1),
            #     "es": {
            #         "find": {"took_ms": es_find_took_ms, "rtt_ms": round(es_find_rtt_ms, 1)},
            #         "msearch": {
            #             "rtt_ms": round(es_msearch_rtt_ms, 1),
            #             "before_took_ms": es_before_took_ms,
            #             "after_took_ms": es_after_took_ms,
            #         },
            #     },
            # },
        },
        ensure_ascii=False,
    )

from datetime import timedelta
import io
import base64
import json
import sys
from pathlib import Path
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

# Add src directory to path for imports to work
_src_dir = Path(__file__).parent.parent
if str(_src_dir) not in sys.path:
    sys.path.insert(0, str(_src_dir))

from config import *
from helpers.helpers import *
from helpers.diff_checker import *
import logging
from time import perf_counter

logger = logging.getLogger("mcp.tools.es_visualization")
logger.info("Đã tải module trực quan Elasticsearch (Visualization).")

def plot_kibana_panel(
    start_time: str = "",
    end_time: str = "",
    interval: str = "1m",
    index_pattern: str = "",
    query: str = "",
    width: int = 1200,
    height: int = 600,
) -> str:
    """
    Vẽ biểu đồ cột số lượng log theo thời gian bằng `date_histogram` (giống panel Kibana) và trả về ảnh PNG (base64) kèm metadata.

    Tham số
    - start_time (str, default=""): Thời gian bắt đầu (ISO 8601 hoặc rỗng → mặc định 15 phút gần nhất).
    - end_time   (str, default=""): Thời gian kết thúc (ISO 8601; end-exclusive).
    - interval   (str, default="1m"): Kích thước bucket (ví dụ: 10s, 1m, 5m, 1h…).
    - index_pattern (str): Pattern index (có thể wildcard, ví dụ `logstash-2025.10.*`). Có kiểm tra/gợi ý gần đúng.
    - query (str, default=""): Truy vấn nội dung (đặt rỗng nếu không lọc).
    - width  (int, default=1200): Rộng ảnh (px).
    - height (int, default=600): Cao ảnh (px).
    - max_xticks (int, default=12): Số nhãn tối đa hiển thị trên trục X (tự giãn thưa).

    Dùng khi nào
    - Cần tổng quan nhanh mật độ log theo thời gian (monitoring, điều tra sự cố).
    - Muốn nhúng biểu đồ (ảnh base64) vào UI/chat mà không phụ thuộc Kibana.
    - Khi người dùng hỏi một số câu như: "Vẽ biểu đồ log theo thời gian trong khoảng A đến B", "Hiển thị số lượng log theo thời gian với bước C", "Xem biểu đồ log của hệ thống D", v.v.

    Hiển thị cho người dùng:
    - Hiển thị ảnh PNG (base64) trong mảng data.
    - Tất cả tham số được sử dụng để chạy tool (kể cả tham số mặc định hoặc rỗng) <Các tham số đi kèm nằm trong paramenters>.
    - Hiển thị metadata đi kèm và những tham số được sử dụng để chạy tool

"""
    max_xticks = 12
    tool_start = perf_counter()
    logger.info("Gọi plot_kibana_panel với start=%s end=%s index=%s query=%s interval=%s",
        start_time,
        end_time,
        index_pattern,
        (query or "").strip()[:120],
        interval,
    )

    if not index_pattern:
        return json.dumps({"error": True, "message": "Thiếu tham số index_pattern."}, ensure_ascii=False)

    # if not check_index_exists(ES_URL, index_pattern):
    #     if index_pattern[-1] == "*":
    #         index_pattern = index_pattern.strip()[:-1]
    #     suggestions = find_similar_strings(index_pattern, INDEX_PATTERN)
    #     if len(suggestions) == 1:
    #         index_pattern = suggestions[0]
    #     else:
    #         return json.dumps(
    #             {
    #                 "error": True,
    #                 "message": f"Không tìm thấy index pattern '{index_pattern}' trong Elasticsearch.",
    #                 "suggestions": suggestions[:10] or ["Không có gợi ý phù hợp."],
    #             },
    #             ensure_ascii=False,
    #         )

    if index_pattern[-1] != "*":
        index_pattern = index_pattern.strip() + "*"

    ok, tinfo = normalize_time_range(start_time, end_time, LOCAL_TZ, default_minutes=15, max_days=3)
    if not ok:
        return json.dumps(tinfo, ensure_ascii=False)
    s_dt = tinfo["s_dt"]
    e_dt = tinfo["e_dt"]

    # Buckets & labels
    step = interval_to_timedelta(interval)
    start_floor = floor_to_interval(s_dt, step)
    max_bucket_dt = floor_to_interval(e_dt - timedelta(microseconds=1), step)

    s_iso = s_dt.isoformat()
    start_time = s_iso
    e_iso = e_dt.isoformat()
    end_time = e_iso
    start_floor_iso = start_floor.isoformat()
    max_bucket_iso = max_bucket_dt.isoformat()
    tz_off = tz_offset_str(LOCAL_TZ)

    show_seconds = step.total_seconds() < 60
    label_fmt = "%H:%M:%S" if show_seconds else "%H:%M"

    # Query ES
    body = {
        "size": 0,
        "track_total_hits": False,
        "query": build_query(s_iso, e_iso, query),
        "aggs": {
            "by_time": {
                "date_histogram": {
                    "field": ES_TIME_FIELD,
                    "fixed_interval": interval,
                    "min_doc_count": 0,
                    "time_zone": tz_off,
                    "extended_bounds": {"min": start_floor_iso, "max": max_bucket_iso},
                }
            }
        },
    }
    es_start = perf_counter()
    filter_path = (
        "aggregations.by_time.buckets.key_as_string,"
        "aggregations.by_time.buckets.doc_count,hits.total"
    )
    res = es_post(f"/_search?request_cache=true&filter_path={filter_path}", body, index_pattern)
    es_rtt_ms = (perf_counter() - es_start) * 1000.0
    es_took_ms = res.get("took")

    buckets = res.get("aggregations", {}).get("by_time", {}).get("buckets", [])
    labels_iso = [b.get("key_as_string") for b in buckets]
    labels_local = [iso_to_local_label(x, fmt=label_fmt) for x in labels_iso]
    counts = [int(b.get("doc_count", 0)) for b in buckets]
    hits_total = int(
        res.get("hits", {}).get("total", {}).get("value", 0)
        if isinstance(res.get("hits", {}).get("total", {}), dict)
        else res.get("hits", {}).get("total", 0)
    )

    # Plot
    n = len(labels_local)
    x = list(range(n))
    shown_labels, shown_idx = [], []
    if n > 0:
        step_n = max(1, n // max(1, max_xticks))
        for i, lab in enumerate(labels_local):
            if i % step_n == 0:
                shown_labels.append(lab)
                shown_idx.append(i)
            else:
                shown_labels.append("")

    dpi = 100
    fig_w = max(6, width / dpi)
    fig_h = max(2.4, height / dpi)
    fig = plt.figure(figsize=(fig_w, fig_h), dpi=dpi)
    ax = plt.gca()
    ax.set_facecolor("white")
    for spine in ["top", "right"]:
        ax.spines[spine].set_visible(False)
    ax.spines["left"].set_color("#E5E7EB")
    ax.spines["bottom"].set_color("#E5E7EB")
    ax.yaxis.grid(True, which="major", linestyle="--", linewidth=0.6, color="#E5E7EB", alpha=1.0)
    ax.xaxis.grid(False)
    for idx in shown_idx:
        ax.axvline(x=idx, color="#E5E7EB", linewidth=0.8, zorder=1)
    ax.bar(x, counts, width=0.9, color=KIBANA_COLOR, edgecolor="none", linewidth=0, zorder=2)
    ax.set_ylabel("count", fontsize=11)
    ax.tick_params(axis="both", labelsize=10)
    if n > 0:
        ax.set_xticks(x)
        ax.set_xticklabels(shown_labels, rotation=0, ha="center")
    if counts:
        ymax = max(counts)
        ax.set_ylim(0, ymax * 1.25)
    ax.text(
        0.005,
        0.98,
        f"{hits_total} hits",
        transform=ax.transAxes,
        ha="left",
        va="top",
        fontsize=12,
        fontweight="bold",
        color="#374151",
    )

    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight")
    plt.close(fig)
    img_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    tool_ms = (perf_counter() - tool_start) * 1000.0
    logger.info(
        "Hoàn thành plot_kibana_panel khoảng=[%s,%s) index=%s interval=%s tool_ms=%.1f es_took_ms=%s es_rtt_ms=%.1f",
        s_iso,
        e_iso,
        index_pattern,
        interval,
        tool_ms,
        es_took_ms,
        es_rtt_ms,
    )

    return json.dumps(
        format_visualization_response(
            # status="ok",
            # info="",
            data=[img_b64],
            # raw=[
            #     {"time": labels_iso[i], "count": counts[i]}
            #     for i in range(len(labels_iso))
            # ],
            metadata={
                "parameters": {
                    "start_time": start_time,
                    "end_time": end_time,
                    "interval": interval,
                    "index_pattern": index_pattern,
                    "query": query,
                    "width": width,
                    "height": height,
                },
                "metrics": {
                    "tool_ms": round(tool_ms, 1),
                    "es": {"took_ms": es_took_ms, "rtt_ms": round(es_rtt_ms, 1)},
                },
            },
        ),
        indent=2,
    )

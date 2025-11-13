from difflib import SequenceMatcher
import logging
from time import perf_counter

def substring_similarity(a: str, b: str) -> float:
    """
    Trả về độ giống cao nhất giữa chuỗi a và bất kỳ đoạn con nào của b.
    Dùng khi a ngắn hơn b.
    """
    a, b = a.lower(), b.lower()
    if a in b:
        return 1.0
    best = 0.0
    len_a = len(a)
    for i in range(len(b) - len_a + 1):
        sub_b = b[i:i + len_a]
        ratio = SequenceMatcher(None, a, sub_b).ratio()
        if ratio > best:
            best = ratio
    return best


def find_similar_strings(target: str, candidates: list[str], threshold: float = 0.7) -> list[str]:
    """
    Trả về danh sách các chuỗi trong candidates có độ giống với target >= threshold.
    Có xử lý đặc biệt khi target ngắn.
    """
    target = target.strip().lower()
    similar = []
    for c in candidates:
        c_lower = c.lower()
        # Ưu tiên khớp trực tiếp (substring)
        if target in c_lower:
            ratio = 1.0
        else:
            # Nếu target ngắn, dùng substring similarity
            if len(target) < len(c_lower):
                ratio = substring_similarity(target, c_lower)
            else:
                ratio = SequenceMatcher(None, target, c_lower).ratio()
        if ratio >= threshold:
            similar.append((c, ratio))
    similar.sort(key=lambda x: x[1], reverse=True)
    return [s for s, _ in similar]


# # Ví dụ
# DEFAULT_INDEX = [
#     "bss_payment_bss_061*",
#     "antispam_vas_043*",
#     "dai198_bss_029*",
#     "bccs_cc_bss_101*",
#     "traces-apm*,logs-apm*,metrics-apm*,apm-*",
#     "kibana_sample_data_logs",
#     "bankplus_bss_036*",
#     "sso2_mss_150*",
#     "airtime_vas_058*",
#     "sms_brandname_vas_106*",
#     "passport_039*",
#     "im_bccs2.0_bss_108*",
#     "(mobile-data-view),traces-apm*,apm-*",
#     "vpg_bankplus_bss_038*",
#     "provisioning_vas_063*",
#     "payment2_bss_201*",
#     "rechargeme_vas_079*",
#     "vmail_mss_042*",
#     "qlctkt-bss-118*",
#     "apm-7.15.2-metric*",
#     "vtracking_mss_097*",
#     "bankplus_bss_036-logupdate*",
#     "metricbeat-*",
#     "apm-*",
#     "nims_mss_029*",
#     "pay199_bss_050*",
#     "voffice2.0_mss_096-kpi*",
#     "voffice2.0_mss_096*",
#     "provisioning_bss_004*",
#     "sale_bss_107*",
#     "data3g_vas_066*",
#     "vsmart_bss_117*",
#     "*"
# ]

# print(find_similar_strings("bss", DEFAULT_INDEX))

import requests

logger = logging.getLogger("mcp.tools.diff_checker")

# def check_index_exists(es_url: str, pattern: str) -> bool:
#     if not pattern:
#         return False
#     if not pattern.endswith("*"):
#         pattern = pattern.strip() + "*"
#     try:
#         url = f"{es_url}/_cat/indices/{pattern}?h=index"
#         start = perf_counter()
#         r = requests.get(url, timeout=1)
#         rtt_ms = (perf_counter() - start) * 1000.0
#         exists = bool(r.text.strip())
#         logger.info(
#             "ES CAT indices check pattern=%s exists=%s rtt_ms=%.1f",
#             pattern,
#             exists,
#             rtt_ms,
#         )
#         return exists
#     except requests.exceptions.Timeout:
#         # timeout -> không fail, nhưng log lại để theo dõi
#         logger.warning(
#             "ES CAT indices timeout pattern=%s (fallback exists=True)",
#             pattern,
#         )
#         return True   # timeout -> không fail
#     except requests.exceptions.RequestException:
#         logger.warning(
#             "ES CAT indices error pattern=%s (fallback exists=True)",
#             pattern,
#         )
#         return True   # lỗi khác -> không fail



def check_index_exists(es_url: str, pattern: str) -> bool:
    if not pattern:
        return False
    pattern = pattern.strip()
    if not pattern.endswith("*"):
        pattern += "*"
    try:
        url = f"{es_url.rstrip('/')}/{pattern}"
        start = perf_counter()
        r = requests.head(
            url,
            params={
                "expand_wildcards": "open,closed,hidden",
                "allow_no_indices": "false",
            },
            timeout=(0.5, 1.5)
        )
        rtt_ms = (perf_counter() - start) * 1000.0
        # HEAD 200 khi có ít nhất 1 index match, 404 khi không có
        if r.status_code == 200:
            logger.info(
                "ES HEAD exists pattern=%s status=%s rtt_ms=%.1f -> True",
                pattern,
                r.status_code,
                rtt_ms,
            )
            return True
        if r.status_code == 404:
            logger.info(
                "ES HEAD exists pattern=%s status=%s rtt_ms=%.1f -> False",
                pattern,
                r.status_code,
                rtt_ms,
            )
            return False
        # các mã khác (401/403/5xx) -> coi như “không fail”
        logger.warning(
            "ES HEAD exists pattern=%s status=%s rtt_ms=%.1f -> fallback True",
            pattern,
            r.status_code,
            rtt_ms,
        )
        return True
    except requests.exceptions.RequestException:
        logger.warning(
            "ES HEAD exists error pattern=%s -> fallback True",
            pattern,
        )
        return True
# Ví dụ:
# print(index_exists_fast("http://192.168.152.139:30920", "aaaa"))


# Cách khác dùng thư viện thử sau nếu cách hiện tại không tốt
# from elasticsearch import Elasticsearch

# es = Elasticsearch("http://192.168.152.139:30920")

# exists = len(es.indices.get(index="logstasj-*", ignore_unavailable=True)) > 0
# print(exists)

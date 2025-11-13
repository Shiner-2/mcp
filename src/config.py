"""
Module cấu hình tập trung cho toàn bộ project.
"""

import os
import requests
from requests.adapters import HTTPAdapter

# ====== CẤU HÌNH ELASTICSEARCH ======
DEFAULT_ES_URL = "http://192.168.152.139:30920"
ES_URL = os.getenv("ES_URL", DEFAULT_ES_URL)
ES_USER = os.getenv("ES_USER", "")
ES_PASS = os.getenv("ES_PASS", "")

# ====== CẤU HÌNH THỜI GIAN ======
DEFAULT_TIME_FIELD = "@timestamp"
DEFAULT_TZ = "Asia/Ho_Chi_Minh"

ES_TIME_FIELD = os.getenv("ES_TIME_FIELD", DEFAULT_TIME_FIELD)
LOCAL_TZ = os.getenv("DEFAULT_TZ", DEFAULT_TZ)

# ====== CẤU HÌNH MCP SERVER ======
ES_TRANSPORT = os.getenv("ES_TRANSPORT", "sse")
MCP_HOST = os.getenv("MCP_HOST", "0.0.0.0")
MCP_PORT = int(os.getenv("MCP_PORT", "8000"))

# ====== CẤU HÌNH UI ======
KIBANA_COLOR = "#6eb299"

# ====== CẤU HÌNH INDEX PATTERN ======
DEFAULT_INDEX = [
    "bss_payment_bss_061*",
    "antispam_vas_043*",
    "dai198_bss_029*",
    "bccs_cc_bss_101*",
    "traces-apm*,logs-apm*,metrics-apm*,apm-*",
    "kibana_sample_data_logs",
    "bankplus_bss_036*",
    "sso2_mss_150*",
    "airtime_vas_058*",
    "sms_brandname_vas_106*",
    "passport_039*",
    "im_bccs2.0_bss_108*",
    "(mobile-data-view),traces-apm*,apm-*",
    "vpg_bankplus_bss_038*",
    "provisioning_vas_063*",
    "payment2_bss_201*",
    "rechargeme_vas_079*",
    "vmail_mss_042*",
    "qlctkt-bss-118*",
    "apm-7.15.2-metric*",
    "vtracking_mss_097*",
    "bankplus_bss_036-logupdate*",
    "metricbeat-*",
    "apm-*",
    "nims_mss_029*",
    "pay199_bss_050*",
    "voffice2.0_mss_096-kpi*",
    "voffice2.0_mss_096*",
    "provisioning_bss_004*",
    "sale_bss_107*",
    "data3g_vas_066*",
    "vsmart_bss_117*",
    "*"
]

INDEX_PATTERN = os.getenv("INDEX_PATTERN", DEFAULT_INDEX)

session = requests.Session()
session.headers.update({"Content-Type": "application/json"})
if ES_USER:
    session.auth = (ES_USER, ES_PASS)

# Tune HTTP connection pooling and keep-alive for lower latency
_pool_conns = int(os.getenv("HTTP_POOL_CONNECTIONS", "16"))
_pool_max = int(os.getenv("HTTP_POOL_MAXSIZE", "64"))
_adapter = HTTPAdapter(pool_connections=_pool_conns, pool_maxsize=_pool_max, max_retries=0)
session.mount("http://", _adapter)
session.mount("https://", _adapter)
session.headers.setdefault("Connection", "keep-alive")
session.headers.setdefault("Accept", "application/json")

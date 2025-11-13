import re

NUM_RUN = re.compile(r"(?<!\d)(?P<body>\d+)(?!\d)")
EMAIL_PATTERN = re.compile(r"(?P<local>[A-Za-z0-9._%+-]+)@(?P<domain>[A-Za-z0-9.-]+\.[A-Za-z]{2,})")


def _mask_by_length(digits: str) -> str:
    n = len(digits)
    if n < 5:
        keep = n
    else:
        keep = 2 if n <= 7 else 3
    return digits[:keep] + "*" * (n - keep)


def mask_numbers(text: str) -> str:
    """Mask numeric sequences not part of email addresses."""
    def _repl(m: re.Match) -> str:
        # Skip if number belongs to an email (part of a word with '@')
        start, end = m.span()
        # Look around: if '@' appears within 30 chars nearby, skip masking
        if '@' in text[max(0, start - 30):min(len(text), end + 30)]:
            return m.group(0)
        body = m.group('body')  # Không cần strip vì đã match chỉ digits
        return _mask_by_length(body)
    return NUM_RUN.sub(_repl, text)


def mask_email(text: str, keep_local: int = 3) -> str:
    def _rep(m: re.Match) -> str:
        local = m.group('local')
        domain = m.group('domain')

        def mask_part(s: str, keep: int) -> str:
            return s[:keep] + '*' * max(0, len(s) - keep) if len(s) > keep else '*' * len(s)

        masked_local = mask_part(local, keep_local)
        return f"{masked_local}@{domain}"

    return EMAIL_PATTERN.sub(_rep, text)


def mask_sensitive(message: str, email_keep_local: int = 3) -> str:
    s = mask_email(message, keep_local=email_keep_local)
    s = mask_numbers(s)
    return s


# Test
if __name__ == '__main__':
    samples = [
        "Liên hệ: 0981234567",
        "Liên hệ: +84 981 234 567",
        "Liên hệ: +84981234567",
        "Số có gạch: 09-8123-4567",
        "Gọi 1234567 hoặc 12345678",
        "Mã OTP của bạn là: 123456. Đừng cho ai biết.",
        "Code 12-3456",
        "Email: example@example.com",
        "Email: 112315654@121646.com",
        "{\"type\":\"response\",\"@timestamp\":\"2025-10-15T09:16:48+00:00\",\"tags\":[],\"pid\":7,\"method\":\"get\",\"statusCode\":200,\"req\":{\"url\":\"/api/index_patterns/_fields_for_wildcard?pattern=logstash-%2A&meta_fields=_source&meta_fields=_id&meta_fields=_type&meta_fields=_index&meta_fields=_score\",\"method\":\"get\",\"headers\":{\"host\":\"192.168.152.139:30068\",\"connection\":\"keep-alive\",\"user-agent\":\"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36\",\"content-type\":\"application/json\",\"kbn-version\":\"7.17.3\",\"accept\":\"*/*\",\"referer\":\"http://192.168.152.139:30068/app/discover\",\"accept-encoding\":\"gzip, deflate\",\"accept-language\":\"en-US,en;q=0.9,vi;q=0.8\"},\"remoteAddress\":\"10.42.0.1\",\"userAgent\":\"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36\",\"referer\":\"http://192.168.152.139:30068/app/discover\"},\"res\":{\"statusCode\":200,\"responseTime\":8,\"contentLength\":24605},\"message\":\"GET /api/index_patterns/_fields_for_wildcard?pattern=logstash-%2A&meta_fields=_source&meta_fields=_id&meta_fields=_type&meta_fields=_index&meta_fields=_score 200 8ms - 24.0KB\"",
        "15/10/2025 14:30:04 INFO [node2_sender.8] 8: MtProcess: Send sms: \"Xin loi, thue bao cua Quy khach chua du dieu kien su dung dich vu Airtime do chua thanh toan tien cong truoc do. Vui long nap tien vao tai khoan hoac goi 1588+so dien thoai nguoi nhan de su dung dich vu nguoi nghe tra tien. Chi tiet LH 18008098 (mien phi).\" from 9118 to 84333882837 sucess"
    ]

    for t in samples:
        print('Original:', t)
        print('Masked:  ', mask_sensitive(t))
        print('---')

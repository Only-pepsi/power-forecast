"""请求参数解析：正整数、日期与日期区间。

原先 admin / enterprise 各抄一份 _positive_int，api 里四处重复日期解析，
口径（夹上限 100、格式 YYYY-MM-DD、start 不得晚于 end）全在这里定。
"""

from datetime import datetime

from .responses import failure, invalid_user_id

DATE_FORMAT = "%Y-%m-%d"


def user_id_param(raw):
    """必填的 user_id 参数；返回 (user_id, 错误响应)。"""
    if raw is None or not str(raw).isdigit() or int(raw) <= 0:
        return None, invalid_user_id()
    return int(raw), None


def positive_int(raw, default, maximum=None):
    """解析正整数；非法值回落 default，超过 maximum 时夹到 maximum。"""
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    if value <= 0:
        return default
    if maximum is not None and value > maximum:
        return maximum
    return value


def date_value(raw, code, label):
    """空值返回 (None, None)；合法返回 (date, None)；否则 (None, 错误响应)。"""
    if not raw:
        return None, None
    try:
        return datetime.strptime(raw, DATE_FORMAT).date(), None
    except ValueError:
        return None, failure(code, f"{label} 格式必须为 YYYY-MM-DD", 400)


def date_range(args):
    """解析 start/end 查询参数，返回 (start, end, 错误响应)。"""
    start, error = date_value(args.get("start"), "invalid_start", "start")
    if error:
        return None, None, error
    end, error = date_value(args.get("end"), "invalid_end", "end")
    if error:
        return None, None, error
    if start and end and start > end:
        return None, None, failure("invalid_range", "start 不能晚于 end", 400)
    return start, end, None

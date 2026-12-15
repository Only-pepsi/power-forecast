from . import db, forecast_service
from core.explain import explain_row


def explain(user_id, base_date=None):
    return db.cached(
        ("explain", user_id, base_date),
        lambda: _explain(user_id, base_date),
    )


def _explain(user_id, base_date):
    max_date = db.get_max_date()
    if max_date is None:
        raise forecast_service.UserNotFound()

    bounds = db.get_user_bounds(user_id)
    if bounds is None:
        raise forecast_service.UserNotFound()

    if base_date is None:
        base_date = max_date
    if base_date > max_date:
        raise forecast_service.BaseDateError("base_date_after_data")
    if base_date < bounds[0]:
        raise forecast_service.BaseDateError("base_date_before_history")

    history = db.get_recent_history(user_id, base_date, 60)
    if len(history) < 14:
        raise forecast_service.InsufficientHistory()

    bundle = forecast_service.get_bundle()
    return explain_row(
        bundle, user_id, [item["kwh"] for item in history], base_date
    )

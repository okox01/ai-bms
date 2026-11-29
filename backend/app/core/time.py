from datetime import date, datetime
from zoneinfo import ZoneInfo

# All current customers are in Bangladesh. Kept in one place so that supporting
# other time zones later means changing only this module.
BUSINESS_TIMEZONE = ZoneInfo("Asia/Dhaka")


def business_today() -> date:
    """Today's date in Bangladesh, which is what a shopkeeper means by "today"."""
    return datetime.now(BUSINESS_TIMEZONE).date()

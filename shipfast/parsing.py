"""T1–T3: parsing helpers. Rules: TASKS.md and DATASET.md."""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal

TASHKENT = dt.timezone(dt.timedelta(hours=5))  # UTC+5, no daylight saving


# ---------------------------------------------------------------- T1: money
_EMPTY_WORDS = {"", "-", "n/a", "na", "null", "none"}
_SPACES = re.compile(r"[\s\u00a0\u202f\u2009]+")
_TOKENS = re.compile(r"so'm|som|uzs|usd|kzt", re.IGNORECASE)
_CENT = Decimal("0.01")


def _digits_from_groups(text: str, sep: str) -> str:
    """Check thousands grouping (first group 1-3 digits, others exactly 3); return digits only."""
    groups = text.split(sep)
    if not groups[0].isdigit() or not (1 <= len(groups[0]) <= 3):
        raise ValueError(f"bad thousands grouping: {text!r}")
    for g in groups[1:]:
        if not g.isdigit() or len(g) != 3:
            raise ValueError(f"bad thousands grouping: {text!r}")
    return "".join(groups)


def parse_amount(value) -> Decimal | None:
    """T1. A money string (or int/Decimal) -> Decimal with exactly 2 decimals, None if empty, ValueError if invalid."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("bool is not an amount")
    if isinstance(value, (int, Decimal)):
        d = Decimal(value)
        if not d.is_finite():
            raise ValueError("amount is not finite")
        q = d.quantize(_CENT)
        if q != d:
            raise ValueError("more than 2 decimals")
        return q
    if not isinstance(value, str):
        raise ValueError(f"unsupported type: {type(value).__name__}")

    s = value.strip()
    if s.lower() in _EMPTY_WORDS:
        return None

    s = _SPACES.sub("", s)       # whitespace, incl. U+00A0, U+202F, U+2009
    s = s.replace("$", "")
    s = _TOKENS.sub("", s)       # so'm, som, UZS, USD, KZT

    negative = s.startswith("-")
    if negative:
        s = s[1:]

    if not re.fullmatch(r"[\d.,]+", s) or not s[0].isdigit() or not s[-1].isdigit():
        raise ValueError(f"bad amount: {value!r}")

    has_dot, has_comma = "." in s, "," in s
    if has_dot and has_comma:
        # the LAST separator is the decimal one, the other is thousands
        dec = "." if s.rfind(".") > s.rfind(",") else ","
        thou = "," if dec == "." else "."
        idx = s.rfind(dec)
        int_part, frac = s[:idx], s[idx + 1:]
        if dec in int_part:
            raise ValueError(f"bad amount: {value!r}")
        int_digits = _digits_from_groups(int_part, thou)
    elif has_dot or has_comma:
        sep = "." if has_dot else ","
        if s.count(sep) == 1:
            left, right = s.split(sep)
            if len(right) in (1, 2):             # decimal separator
                if not left.isdigit():
                    raise ValueError(f"bad amount: {value!r}")
                int_digits, frac = left, right
            elif len(right) == 3:                # thousands separator
                int_digits, frac = _digits_from_groups(s, sep), ""
            else:
                raise ValueError(f"bad amount: {value!r}")
        else:                                    # appears more than once -> thousands
            int_digits, frac = _digits_from_groups(s, sep), ""
    else:
        int_digits, frac = s, ""

    if len(frac) > 2:
        raise ValueError(f"more than 2 decimals: {value!r}")
    result = Decimal(f"{int_digits}.{frac or '0'}").quantize(_CENT)
    return -result if negative else result


# ------------------------------------------------------------ T2: date/time
_TZ = r"\s*(Z|[+-]\d{2}:?\d{2})?"
_TIME = r"(\d{1,2}):(\d{2})(?::(\d{2}))?"
_RE_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})[Tt ]\s*" + _TIME + _TZ)
_RE_DMY = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})\s+" + _TIME + _TZ)
_RE_US = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})\s+" + _TIME + _TZ)
_RE_EPOCH = re.compile(r"\d{9,11}")


def _to_tashkent(naive: dt.datetime, tz_text: str | None) -> dt.datetime:
    """No tz text -> already Tashkent local time. Otherwise convert to Tashkent, drop tzinfo."""
    if not tz_text:
        return naive
    if tz_text.upper() == "Z":
        tz = dt.timezone.utc
    else:
        sign = 1 if tz_text[0] == "+" else -1
        digits = tz_text[1:].replace(":", "")
        tz = dt.timezone(sign * dt.timedelta(hours=int(digits[:2]), minutes=int(digits[2:])))
    return naive.replace(tzinfo=tz).astimezone(TASHKENT).replace(tzinfo=None)


def parse_datetime(value) -> dt.datetime | None:
    """T2. Any supported timestamp -> NAIVE datetime in Tashkent local time (UTC+5). None if empty."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"unsupported type: {type(value).__name__}")
    s = value.strip()
    if not s:
        return None

    if _RE_EPOCH.fullmatch(s):                   # Unix epoch seconds (UTC)
        try:
            return dt.datetime.fromtimestamp(int(s), tz=TASHKENT).replace(tzinfo=None)
        except (OverflowError, OSError):
            raise ValueError(f"bad epoch: {value!r}")

    m = _RE_ISO.fullmatch(s)
    if m:
        y, mo, d, h, mi, sec, tz_text = m.groups()
    else:
        m = _RE_DMY.fullmatch(s)
        if m:
            d, mo, y, h, mi, sec, tz_text = m.groups()
        else:
            m = _RE_US.fullmatch(s)
            if m:
                mo, d, y, h, mi, sec, tz_text = m.groups()   # US export: MM/DD/YYYY
            else:
                raise ValueError(f"bad datetime: {value!r}")

    # datetime(...) raises ValueError for impossible dates such as 31.11.2026
    naive = dt.datetime(int(y), int(mo), int(d), int(h), int(mi), int(sec or 0))
    return _to_tashkent(naive, tz_text)


_D_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_D_DMY = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})")
_D_US = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")


def parse_date(value) -> dt.date | None:
    """T2. YYYY-MM-DD, DD.MM.YYYY or MM/DD/YYYY -> date. None if empty."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"unsupported type: {type(value).__name__}")
    s = value.strip()
    if not s:
        return None
    m = _D_ISO.fullmatch(s)
    if m:
        y, mo, d = m.groups()
        return dt.date(int(y), int(mo), int(d))
    m = _D_DMY.fullmatch(s)
    if m:
        d, mo, y = m.groups()
        return dt.date(int(y), int(mo), int(d))
    m = _D_US.fullmatch(s)
    if m:
        mo, d, y = m.groups()
        return dt.date(int(y), int(mo), int(d))
    raise ValueError(f"bad date: {value!r}")


# ------------------------------------------------------- T3: weight, phone
_RE_WEIGHT = re.compile(r"(\d+[.,]\d+|\d+|[.,]\d+)\s*(kg|g)?", re.IGNORECASE)


def parse_weight(value) -> float | None:
    """T3. '1.5', '1,5', '2.25 kg', '1500g' -> kilograms rounded to 3 decimals. None if empty."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("bool is not a weight")
    if isinstance(value, (int, float)):
        return round(float(value), 3)
    if not isinstance(value, str):
        raise ValueError(f"unsupported type: {type(value).__name__}")
    s = value.strip()
    if not s:
        return None
    m = _RE_WEIGHT.fullmatch(s)
    if not m:
        raise ValueError(f"bad weight: {value!r}")
    number, unit = m.groups()
    kg = float(number.replace(",", "."))
    if unit and unit.lower() == "g":
        kg /= 1000
    return round(kg, 3)


def normalize_phone(value) -> str | None:
    """T3. Any Uzbek phone spelling -> '+998XXXXXXXXX', or None if it isn't a valid Uzbek number."""
    if value is None:
        return None
    digits = re.sub(r"\D", "", str(value))
    if len(digits) == 12 and digits.startswith("998"):
        return "+" + digits
    if len(digits) == 9:
        return "+998" + digits
    if len(digits) == 10 and digits.startswith("8"):
        return "+998" + digits[-9:]
    return None
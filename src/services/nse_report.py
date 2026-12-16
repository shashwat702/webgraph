"""Read the exchange's dated end-of-day equity report for a market-wide ranking."""

import csv
import io
import re
import zipfile
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from time import monotonic
from urllib.parse import quote, urlsplit

import httpx

from services.local_data import fetch_resource, terms

NSE_HOSTS = {"www.nseindia.in", "nseindia.in", "www.nseindia.com", "nseindia.com"}
REPORTS = "https://www.nseindia.com/all-reports"
ARCHIVE = "nsearchives.nseindia.com"
INDIA = timezone(timedelta(hours=5, minutes=30))


def price_request(root, question):
    if urlsplit(root).hostname not in NSE_HOSTS:
        return None
    words = terms(question)
    if not words & {"stock", "share", "equity"}:
        return None
    upper = words & {"highest", "maximum", "costliest", "expensive", "max"}
    lower = words & {"lowest", "minimum", "cheapest", "min"}
    if bool(upper) == bool(lower):
        return None
    allowed = terms("stock share equity highest maximum max costliest most expensive lowest minimum min least cheapest "
                    "price priced trading traded closing close opening open intraday high low latest last day daily "
                    "market NSE India Indian rupees per company name value currently today right now live current "
                    "give find has its trading on and today")
    if words - allowed:
        return None
    if words & {"live", "now", "currently", "current"}:
        return "live", bool(upper)
    field = "ClsPric"
    if "open" in words or "opening" in words:
        field = "OpnPric"
    elif words & {"intraday", "high", "low"}:
        field = "LwPric" if "low" in words or ("high" not in words and lower) else "HghPric"
    return field, bool(upper)


def report_prices(data, day, field, largest):
    best, winners, count = None, [], 0
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        files = [f for f in archive.infolist() if f.filename.lower().endswith(".csv")]
        if len(files) != 1 or files[0].file_size > 12 * 1024 * 1024:
            raise ValueError("Unexpected report format.")
        with archive.open(files[0]) as stream, io.TextIOWrapper(stream, encoding="utf-8-sig", newline="") as file:
            for row in csv.DictReader(file):
                if (row.get("TradDt") != day.isoformat() or row.get("Sgmt") != "CM" or
                        row.get("SctySrs") != "EQ" or row.get("FinInstrmTp") != "STK"):
                    continue
                value = Decimal(row[field]) if row.get(field) else None
                if value is None or not value.is_finite() or value <= 0:
                    continue
                count += 1
                if best is None or (value > best if largest else value < best):
                    best, winners = value, []
                if value == best:
                    winners.append((row["TckrSymb"], row["FinInstrmNm"]))
    return best, sorted(set(winners)), count


def lookup_price(root, source_id, question, request, deadline):
    field, largest = request
    fallback = {"answer": None, "matches": [], "links": [{"url": REPORTS, "label": "NSE daily reports"}]}
    if field == "live":
        return {**fallback, "checks": ["The question requested a live quote. The available report type is end-of-day."],
                "note": "This source provides end-of-day reports. Ask for the highest or lowest closing price to compare published prices."}
    today = datetime.now(INDIA).date()
    attempted = 0
    for offset in range(8):
        day = today - timedelta(days=offset)
        if monotonic() >= deadline or (offset and re.search(r"\btoday\b", question, re.I)):
            break
        url = f"https://{ARCHIVE}/content/cm/BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv.zip"
        try:
            attempted += 1
            _, _, data = fetch_resource(url, {"application/zip", "application/octet-stream", "application/x-zip-compressed"},
                                        allowed_hosts={ARCHIVE}, timeout=4, deadline=deadline)
            value, winners, count = report_prices(data, day, field, largest)
        except (OSError, httpx.HTTPError, ValueError, zipfile.BadZipFile, InvalidOperation, KeyError, csv.Error):
            continue
        if not winners:
            continue
        metric = {"ClsPric": "closing price", "HghPric": "intraday high", "LwPric": "intraday low", "OpnPric": "opening price"}[field]
        names = ", ".join(f"{name} ({symbol})" for symbol, name in winners[:5])
        if len(winners) > 5:
            names += f" and {len(winners) - 5} others"
        amount = f"₹{value:,.2f}"
        answer = f"{names} — {amount} per share, the {'highest' if largest else 'lowest'} {metric} among {count:,} EQ-series entries with a reported price on {day:%d %b %Y}."
        matches = [{"source_id": source_id, "title": "NSE capital market daily report", "label": root,
                    "url": url, "position": i, "heading": f"{day.isoformat()} · EQ series",
                    "text": f"{name} | {symbol} | {metric}: {amount}", "origin": "report"}
                   for i, (symbol, name) in enumerate(winners[:5], 1)]
        return {"answer": {"text": answer, "citation": matches[0]}, "matches": matches,
                "checks": [f"Filtered the {day.isoformat()} cash-market report to EQ-series stock entries for that trading date.",
                           f"Compared {count:,} positive finite values in {field} ({metric}) and selected the {'maximum' if largest else 'minimum'}."],
                "links": [{"url": "https://www.nseindia.com/get-quotes/equity?symbol=" + quote(winners[0][0], safe=""),
                           "label": "Open the security on NSE"}, {"url": REPORTS, "label": "Open NSE daily reports"}]}
    return {**fallback, "checks": [f"Tried {attempted} dated report(s). No usable ranking was returned."],
            "note": "A dated NSE report with the requested prices could not be verified for this period."}

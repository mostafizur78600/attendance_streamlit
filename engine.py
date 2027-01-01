"""Attendance calculations, independent of Streamlit. All durations use seconds."""
import re
from datetime import datetime, date, time, timedelta
from numbers import Real
import pandas as pd

DAY = 86400
PRESENT = {"P", "PRESENT"}
HALF = {"½P", "1/2P", "HP"}
OFF = {"WO", "WOA", "WOP"}
ABSENT = {"A", "ABSENT"}
LEAVE = {"L", "LEAVE", "CL", "SL", "EL"}
HOLIDAY = {"H", "HO", "HOLIDAY"}
WORK_STATUS = PRESENT | HALF | {"WOP", "HOP"}
LABELS = {"shift", "in time", "out time", "late by", "early by", "total ot", "t duration", "status"}

def clean(v):
    return "" if pd.isna(v) else str(v).strip()

def duration(v):
    if pd.isna(v) or clean(v) in {"", "-"}:
        return None
    if isinstance(v, timedelta):
        return round(v.total_seconds())
    if isinstance(v, (datetime, time)):
        return v.hour*3600 + v.minute*60 + v.second
    if isinstance(v, Real):
        return round(v*DAY) if v >= 0 else None
    m = re.fullmatch(r"(\d+):(\d{2})(?::(\d{2}))?", clean(v))
    if not m:
        return None
    h, mi, sec = int(m[1]), int(m[2]), int(m[3] or 0)
    return h*3600+mi*60+sec if mi < 60 and sec < 60 else None

def fmt(seconds):
    if pd.isna(seconds):
        return "N/A"
    n = round(seconds)
    sign = "-" if n < 0 else ""
    n = abs(n)
    return f"{sign}{n//3600:02d}:{n%3600//60:02d}:{n%60:02d}"

def clock(v, *, endpoint=False):
    if pd.isna(v):
        return None
    if isinstance(v, (datetime, time, Real)):
        n = duration(v)
    else:
        s = clean(v).upper().replace(" ", "")
        m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?(?::(\d{2}))?(AM|PM)?", s)
        if not m or (not endpoint and m[2] is None):
            return None
        h, mi, sec = int(m[1]), int(m[2] or 0), int(m[3] or 0)
        if mi >= 60 or sec >= 60:
            return None
        if m[4] and 1 <= h <= 12:
            h = h%12 + (12 if m[4]=="PM" else 0)
        # Export uses redundant AM/PM suffixes on 24-hour values (22:00PM).
        n = h*3600 + mi*60 + sec
    if n is None or not 0 <= n <= DAY:
        return None
    if endpoint:
        return n
    # This report uses zero time as its missing-punch sentinel.
    return n if 0 < n < DAY else None

def shift_range(v):
    parts = re.split(r"[-–—]", clean(v))
    if len(parts) != 2:
        return None
    start, end = (clock(x, endpoint=True) for x in parts)
    if start is None or end is None or start == DAY or start == end:
        return None
    return start, end + DAY if end < start else end

def align_night(n, target):
    if n is None:
        return None
    return min((n, n+DAY), key=lambda x: abs(x-target))

def calculate_day(shift, in_time, out_time, status, excel_duration, excel_ot=None,
                  excel_late=None, excel_early=None):
    bounds = shift_range(shift)
    pin, pout = clock(in_time), clock(out_time)
    expected = status in WORK_STATUS
    issues = []
    missing = False
    if expected or pin is not None or pout is not None:
        if pin is None:
            issues.append("Missing/invalid entry")
            missing = True
        if pout is None:
            issues.append("Missing/invalid exit")
            missing = True
    if bounds and bounds[1] >= DAY:
        pin = align_night(pin, bounds[0])
        pout = align_night(pout, bounds[1])
    actual = None
    if pin is not None and pout is not None:
        if pout <= pin or pout-pin >= DAY:
            issues.append("Invalid/ambiguous punch order")
        else:
            actual = pout-pin
    elif not missing:
        actual = 0
    if expected and not bounds:
        issues.append("No fixed/recognized shift")
    if not expected and (pin is not None or pout is not None):
        issues.append("Punch on non-present status")
    late = early = extra = None
    if bounds and (expected or pin is not None or pout is not None):
        start, end = bounds
        if pin is not None:
            late = max(0, pin-start)
        if pout is not None:
            early = max(0, end-pout)
            extra = max(0, pout-end)
    reported = duration(excel_duration)
    delta = actual-reported if actual is not None and reported is not None else None
    if reported is None:
        issues.append("Excel duration unavailable")
    if actual is None and reported is not None and reported > 0:
        issues.append("Reported duration without valid punch pair")
    return {
        "Shift Start": fmt(bounds[0]) if bounds else "N/A",
        "Shift End": (fmt(bounds[1]%DAY) + (" (+1 day)" if bounds[1]>=DAY else "")) if bounds else "N/A",
        "Scheduled Seconds": bounds[1]-bounds[0] if bounds else None,
        "Working Seconds": actual, "Excel Working Seconds": reported,
        "Difference Seconds": delta, "Late Seconds": late, "Early Seconds": early,
        "Extra Seconds": extra, "Excel OT Seconds": duration(excel_ot),
        "Excel Late Seconds": duration(excel_late), "Excel Early Seconds": duration(excel_early),
        "Missing Punch": missing, "Review": "; ".join(issues),
    }

def parse_day_header(value, report_month=None):
    s = clean(value)
    m = re.match(r"^(\d{1,2})[-/ ]([A-Za-z]{3})$", s)
    if not m:
        return None
    day = int(m.group(1))
    if report_month:
        try:
            return date(report_month.year, report_month.month, day)
        except ValueError:
            return None
    return None

def detect_report_month(df):
    for _, row in df.iterrows():
        for v in row:
            s = clean(v)
            m = re.search(r"(\d{1,2}[-/][A-Za-z]{3}[-/]\d{4})", s)
            if m:
                try:
                    return datetime.strptime(m.group(1).replace("/", "-"), "%d-%b-%Y").date()
                except ValueError:
                    pass
    return None

def parse_sheet(df, sheet_name):
    df = df.copy()
    df = df.where(pd.notna(df), None)
    month_start = detect_report_month(df)
    records, summaries = [], []
    if month_start is None:
        return records, summaries
    nrows, ncols = df.shape

    for r in range(nrows):
        row = [clean(x) for x in df.iloc[r].tolist()]
        # EmployeeCode row is the anchor for each employee block.
        code_col = next((i for i, v in enumerate(row) if v.lower().startswith("employeecode")), None)
        if code_col is None:
            continue
        code = next((clean(df.iat[r, c]) for c in range(code_col + 1, ncols)
                     if clean(df.iat[r, c]) and not clean(df.iat[r, c]).lower().startswith("employeename")), "")
        name_col = next((i for i, v in enumerate(row) if v.lower().startswith("employeename")), None)
        name = ""
        if name_col is not None:
            name = next((clean(df.iat[r, c]) for c in range(name_col + 1, ncols) if clean(df.iat[r, c])), "")

        # Day header is normally the next row. Find date-like cells across it.
        day_row = r + 1
        if day_row >= nrows:
            continue
        day_cells = []
        for c in range(ncols):
            d = parse_day_header(df.iat[day_row, c], month_start)
            if d is not None:
                day_cells.append((c, d))
        if not day_cells:
            continue

        # Locate the following row labels in the employee block.
        label_rows = {}
        summary_text = ""
        for rr in range(r + 1, min(r + 13, nrows)):
            label = clean(df.iat[rr, code_col]).lower() if code_col < ncols else ""
            if label in LABELS:
                label_rows[label] = rr
            # Summary is a single cell containing Total Present / Total Absent.
            for cc in range(ncols):
                txt = clean(df.iat[rr, cc])
                if "Total Present" in txt and "Total Absent" in txt:
                    summary_text = txt
        if "status" not in label_rows:
            continue

        def get_cell(label, col):
            rr = label_rows.get(label)
            return df.iat[rr, col] if rr is not None and col < ncols else None

        employee_rows = []
        for col, day in day_cells:
            status = clean(get_cell("status", col)).upper()
            if not status:
                continue
            shift = clean(get_cell("shift", col))
            in_time = clean(get_cell("in time", col))
            out_time = clean(get_cell("out time", col))
            result = calculate_day(shift, get_cell("in time", col), get_cell("out time", col), status,
                                   get_cell("t duration", col), get_cell("total ot", col),
                                   get_cell("late by", col), get_cell("early by", col))
            employee_rows.append({
                "Date": day, "Day": day.strftime("%a"),
                "Employee Code": code, "Employee Name": name,
                "Shift": shift, "Status": status,
                "In Time": in_time, "Out Time": out_time,
                "Source Sheet": sheet_name, **result
            })
        if employee_rows:
            records.extend(employee_rows)
            summaries.append({"Employee Code": code, "Employee Name": name,
                              "Summary Text": summary_text, "Source Sheet": sheet_name})
    return records, summaries

def load_workbook(upload):
    xls = pd.ExcelFile(upload)
    all_records, all_summaries = [], []
    for sheet in xls.sheet_names:
        raw = pd.read_excel(xls, sheet_name=sheet, header=None, dtype=object)
        recs, sums = parse_sheet(raw, sheet)
        all_records.extend(recs)
        all_summaries.extend(sums)
    if not all_records:
        raise ValueError("No employee attendance blocks were detected. Please upload the Monthly Detailed Attendance Report Excel format.")
    data = pd.DataFrame(all_records)
    data["Date"] = pd.to_datetime(data["Date"])
    data = data.drop_duplicates(subset=["Employee Code", "Date"], keep="last")
    return data, pd.DataFrame(all_summaries)

# Compute every view from the same filtered records, with exact seconds.
def apply_thresholds(df, late_minutes=0, early_minutes=0, discrepancy_minutes=1):
    df = df.copy()
    df["Late Record"] = df["Late Seconds"].gt(late_minutes*60)
    df["Early Record"] = df["Early Seconds"].gt(early_minutes*60)
    df["Duration Discrepancy"] = df["Difference Seconds"].abs().gt(discrepancy_minutes*60)
    return df

def summarize(df):
    status = df["Status"]
    l, e = df["Late Record"], df["Early Record"]
    valid = df["Working Seconds"].notna()
    comparable = df["Difference Seconds"].notna()
    def total(key, subset=None):
        series = df[key] if subset is None else df.loc[subset,key]
        return fmt(series.sum()) if series.notna().any() or len(series)==0 else "N/A"
    return {
        "Records": len(df), "Present": int(status.isin(PRESENT).sum()),
        "Half Present": int(status.isin(HALF).sum()), "Absent": int(status.isin(ABSENT).sum()),
        "Weekly Off": int(status.isin(OFF).sum()), "Weekly Off Present": int(status.eq("WOP").sum()),
        "Leave": int(status.isin(LEAVE).sum()), "Holiday": int(status.isin(HOLIDAY).sum()),
        "Other Status": int((~status.isin(PRESENT|HALF|ABSENT|OFF|LEAVE|HOLIDAY)).sum()),
        "Actual Working Time": total("Working Seconds"), "Excel Working Time": total("Excel Working Seconds"),
        "Comparable Difference": total("Difference Seconds"),
        "Late Records": int(l.sum()), "Total Late": total("Late Seconds", l),
        "Early Exit Records": int(e.sum()), "Total Early Exit": total("Early Seconds", e),
        "Extra After Shift": total("Extra Seconds"), "Excel Overtime": total("Excel OT Seconds"),
        "Missing Punch Days": int(df["Missing Punch"].sum()), "Unknown Working Days": int((~valid).sum()),
        "Comparable Days": int(comparable.sum()), "Duration Discrepancies": int(df["Duration Discrepancy"].sum()),
        "Review Records": int(df["Review"].ne("").sum()),
    }

def employee_summary(df):
    rows = [{"Employee Code": code, "Employee Name": name, **summarize(group)}
            for (code,name),group in df.groupby(["Employee Code","Employee Name"], sort=True)]
    return pd.DataFrame(rows, columns=["Employee Code","Employee Name", *summarize(df).keys()])

DISPLAY_MAP = {
    "Scheduled Seconds": "Scheduled Time", "Working Seconds": "Actual Working Time",
    "Excel Working Seconds": "Excel Working Time", "Difference Seconds": "Difference (Actual - Excel)",
    "Late Seconds": "Late By", "Early Seconds": "Early By", "Extra Seconds": "Extra After Shift",
    "Excel OT Seconds": "Excel Overtime", "Excel Late Seconds": "Excel Late By", "Excel Early Seconds": "Excel Early By",
}
def daily_view(df):
    df = df.copy().sort_values(["Date","Employee Code"])
    for raw, name in DISPLAY_MAP.items():
        df[name] = df[raw].map(fmt)
    df["Date"] = df["Date"].dt.strftime("%Y-%m-%d")
    return df[["Date","Day","Employee Code","Employee Name","Shift","Shift Start","Shift End","Status",
               "In Time","Out Time","Scheduled Time","Late By","Early By","Actual Working Time","Excel Working Time",
               "Difference (Actual - Excel)","Extra After Shift","Excel Overtime","Excel Late By","Excel Early By",
               "Late Record","Early Record","Duration Discrepancy","Missing Punch","Review","Source Sheet"]]

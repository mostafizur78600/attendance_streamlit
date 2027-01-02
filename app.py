import re
from datetime import datetime, date, time, timedelta
from io import BytesIO

import pandas as pd
import streamlit as st

st.set_page_config(page_title="Attendance Analyzer", page_icon="🕒", layout="wide")

LABELS = {"shift", "in time", "out time", "late by", "early by", "total ot", "t duration", "status"}

def clean(v):
    if pd.isna(v):
        return ""
    return str(v).strip()

def parse_duration(value):
    """Convert Excel time/duration/text such as 07:45 or 00:22:13 into minutes."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return 0
    if isinstance(value, timedelta):
        return int(value.total_seconds() // 60)
    if isinstance(value, (datetime, time)):
        return value.hour * 60 + value.minute
    if isinstance(value, (int, float)):
        # Excel time fraction
        if 0 <= value < 1:
            return int(round(value * 24 * 60))
        return int(round(value))
    s = str(value).strip()
    if not s or s in {"-", "00:00", "00:00:00"}:
        return 0
    m = re.match(r"^(-?)(\d{1,3}):(\d{2})(?::(\d{2}))?$", s)
    if not m:
        return 0
    sign = -1 if m.group(1) else 1
    h, minute, sec = int(m.group(2)), int(m.group(3)), int(m.group(4) or 0)
    return sign * (h * 60 + minute + sec / 60)

def fmt_minutes(minutes):
    minutes = max(0, int(round(minutes)))
    return f"{minutes // 60:02d}:{minutes % 60:02d}"

def parse_clock_minutes(value):
    """Parse punch/shift clock values such as 18:31:57, 06:30PM or 22:00PM."""
    s = clean(value).upper().replace(" ", "")
    if not s or s in {"-", "00:00", "00:00:00"}:
        return None
    m = re.match(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?(AM|PM)?$", s)
    if not m:
        return None
    hour, minute, second = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
    suffix = m.group(4)
    if suffix and 1 <= hour <= 12:
        hour = hour % 12 + (12 if suffix == "PM" else 0)
    if hour > 23 or minute > 59 or second > 59:
        return None
    return hour * 60 + minute + second / 60

def parse_shift_range(value):
    """Return start/end minutes for displayed shifts, including overnight shifts."""
    s = clean(value).upper().replace(" ", "")
    if not s or s in {"NS", "WO", "OFF", "HOLIDAY", "A"}:
        return None
    parts = re.split(r"[-–—]", s)
    if len(parts) != 2:
        return None
    def endpoint(token):
        if re.fullmatch(r"\d{1,2}", token):
            h = int(token)
            return h * 60 if 0 <= h <= 23 else None
        return parse_clock_minutes(token)
    start, end = endpoint(parts[0]), endpoint(parts[1])
    if start is None or end is None:
        return None
    if end <= start:
        end += 24 * 60
    return start, end

def calculate_working_minutes(in_time, out_time):
    """Actual elapsed punch time, without automatic break deductions."""
    start = parse_clock_minutes(in_time)
    end = parse_clock_minutes(out_time)
    if start is None or end is None:
        return 0
    return (end - start) % (24 * 60)


def calculate_expected_minutes(shift, status):
    """Scheduled hours, excluding weekly offs, holidays and leave."""
    if clean(status).upper() in {"WO", "WOA", "WOP", "L", "LEAVE", "CL", "SL", "EL", "H", "HO", "HOLIDAY"}:
        return 0
    bounds = parse_shift_range(shift)
    return bounds[1] - bounds[0] if bounds else 0


def calculate_shift_deviations(shift, in_time, out_time, status):
    """Calculate late entry and early exit from the displayed shift boundaries."""
    if clean(status).upper() not in {"P", "PRESENT", "½P", "1/2P", "HP"}:
        return 0, 0
    shift_range = parse_shift_range(shift)
    punch_in = parse_clock_minutes(in_time)
    punch_out = parse_clock_minutes(out_time)
    if shift_range is None or punch_in is None or punch_out is None:
        return 0, 0
    start, end = shift_range
    if end >= 24 * 60:
        if punch_in < start - 12 * 60:
            punch_in += 24 * 60
        if punch_out < start:
            punch_out += 24 * 60
    late = max(0, punch_in - start)
    early = max(0, end - punch_out)
    return int(round(late)), int(round(early))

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
    return day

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
            # Recalculate against the displayed shift and actual punch times.
            # The workbook's Late By / Early By values may use another shift rule.
            late, early = calculate_shift_deviations(shift, in_time, out_time, status)
            work = calculate_working_minutes(in_time, out_time)
            expected = calculate_expected_minutes(shift, status)
            ot = parse_duration(get_cell("total ot", col))
            employee_rows.append({
                "Date": day, "Day": day.strftime("%a"),
                "Employee Code": code, "Employee Name": name,
                "Shift": shift, "Status": status,
                "In Time": in_time, "Out Time": out_time,
                "Late By (min)": late, "Early By (min)": early,
                "Working Minutes": work, "Expected Working Minutes": expected, "Overtime Minutes": ot,
                "Late By": fmt_minutes(late), "Early By": fmt_minutes(early),
                "Working Time": fmt_minutes(work), "Expected Working Time": fmt_minutes(expected), "Overtime": fmt_minutes(ot),
                "Source Sheet": sheet_name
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

def metric_count(df, status):
    return int(df["Status"].isin(status).sum())

st.title("🕒 Attendance Analysis Dashboard")
st.caption("Upload the Monthly Detailed Attendance Report Excel file to analyse attendance, shift-wise late entry, early exit and working hours.")

upload = st.file_uploader("Upload attendance Excel file", type=["xlsx", "xls"])
if not upload:
    st.info("Upload your attendance workbook to generate the dashboard and employee-wise report.")
    st.stop()

try:
    data, source_summaries = load_workbook(upload)
except Exception as e:
    st.error(f"Could not read the attendance workbook: {e}")
    st.stop()

# Filters
with st.sidebar:
    st.header("Filters")
    date_min, date_max = data["Date"].min().date(), data["Date"].max().date()
    date_range = st.date_input("Date range", value=(date_min, date_max), min_value=date_min, max_value=date_max)
    employee_options = sorted(data["Employee Name"].fillna("").unique().tolist())
    selected_employees = st.multiselect("Employees", employee_options, default=employee_options)
    status_options = sorted(data["Status"].unique().tolist())
    selected_status = st.multiselect("Status", status_options, default=status_options)
    late_threshold = st.number_input("Late entry threshold (minutes)", min_value=0, max_value=180, value=0)
    early_threshold = st.number_input("Early exit threshold (minutes)", min_value=0, max_value=180, value=0)

filtered = data.copy()
if isinstance(date_range, tuple) and len(date_range) == 2:
    filtered = filtered[(filtered["Date"].dt.date >= date_range[0]) & (filtered["Date"].dt.date <= date_range[1])]
if selected_employees:
    filtered = filtered[filtered["Employee Name"].isin(selected_employees)]
else:
    filtered = filtered.iloc[0:0]
if selected_status:
    filtered = filtered[filtered["Status"].isin(selected_status)]
else:
    filtered = filtered.iloc[0:0]

# Count statuses, treating P as present and WO as weekly off.
present = metric_count(filtered, {"P", "PRESENT"})
half_present = metric_count(filtered, {"½P", "1/2P", "HP"})
absent = metric_count(filtered, {"A", "ABSENT"})
weekly_off = metric_count(filtered, {"WO", "WOA", "WOP"})
weekly_off_present = metric_count(filtered, {"WOP"})
leave = metric_count(filtered, {"L", "LEAVE", "CL", "SL", "EL"})
holiday = metric_count(filtered, {"H", "HO", "HOLIDAY"})
late_df = filtered[(filtered["Status"].isin(["P", "PRESENT"])) & (filtered["Late By (min)"] > late_threshold)]
early_df = filtered[(filtered["Status"].isin(["P", "PRESENT"])) & (filtered["Early By (min)"] > early_threshold)]
working_minutes = filtered["Working Minutes"].sum()
late_minutes = int(late_df["Late By (min)"].sum())
early_minutes = int(early_df["Early By (min)"].sum())
total_days = len(filtered)
unique_employees = filtered["Employee Code"].nunique()

st.subheader("Overall summary")
cols = st.columns(5)
for col, label, value in [
    (cols[0], "Employees", unique_employees),
    (cols[1], "Full present days", present),
    (cols[2], "Absent days", absent),
    (cols[3], "Weekly offs", weekly_off),
    (cols[4], "Leave / holidays", leave + holiday),
]:
    col.metric(label, f"{value:,}")
cols2 = st.columns(4)
cols2[0].metric("Half-present days", half_present)
cols2[1].metric("Weekly-off present", weekly_off_present)
cols2[2].metric("Total working time", fmt_minutes(working_minutes))
cols2[3].metric("Late entry records", len(late_df))
#
cols3 = st.columns(3)
cols3[0].metric("Total late time", fmt_minutes(late_minutes))
cols3[1].metric("Early exit records", len(early_df))
cols3[2].metric("Total early-exit time", fmt_minutes(early_minutes))
cols4 = st.columns(3)
cols4[0].metric("Overtime", fmt_minutes(int(filtered["Overtime Minutes"].sum())))
cols4[1].metric("Attendance records", total_days)
cols4[2].metric("Total expected working time", fmt_minutes(filtered["Expected Working Minutes"].sum()))

st.divider()
left, right = st.columns(2)
with left:
    st.subheader("Attendance status distribution")
    status_counts = filtered["Status"].value_counts().rename_axis("Status").reset_index(name="Days")
    if not status_counts.empty:
        st.bar_chart(status_counts.set_index("Status"))
with right:
    st.subheader("Employee-wise working time")
    emp_work = filtered.groupby(["Employee Code", "Employee Name"], dropna=False)[["Working Minutes", "Expected Working Minutes"]].sum().reset_index()
    emp_work["Working Time"] = emp_work["Working Minutes"].apply(fmt_minutes)
    emp_work["Expected Working Time"] = emp_work["Expected Working Minutes"].apply(fmt_minutes)
    st.dataframe(emp_work[["Employee Code", "Employee Name", "Working Time", "Expected Working Time"]].sort_values("Employee Name"), use_container_width=True, hide_index=True)

st.divider()
st.subheader("Employee-wise summary")
emp_summary = filtered.groupby(["Employee Code", "Employee Name"], dropna=False).agg(
    Present=("Status", lambda x: x.isin(["P", "PRESENT"]).sum()),
    Half_Present=("Status", lambda x: x.isin(["½P", "1/2P", "HP"]).sum()),
    Absent=("Status", lambda x: x.isin(["A", "ABSENT"]).sum()),
    Weekly_Off=("Status", lambda x: x.isin(["WO", "WOA", "WOP"]).sum()),
    Weekly_Off_Present=("Status", lambda x: x.isin(["WOP"]).sum()),
    Leave=("Status", lambda x: x.isin(["L", "LEAVE", "CL", "SL", "EL"]).sum()),
    Holiday=("Status", lambda x: x.isin(["H", "HO", "HOLIDAY"]).sum()),
    Late_Records=("Late By (min)", lambda x: int((x > late_threshold).sum())),
    Late_Minutes=("Late By (min)", "sum"),
    Early_Exit_Records=("Early By (min)", lambda x: int((x > early_threshold).sum())),
    Early_Minutes=("Early By (min)", "sum"),
    Working_Minutes=("Working Minutes", "sum"),
    Expected_Working_Minutes=("Expected Working Minutes", "sum"),
    Overtime_Minutes=("Overtime Minutes", "sum"),
    Days=("Date", "count")
).reset_index()
for c in ["Late_Minutes", "Early_Minutes", "Working_Minutes", "Expected_Working_Minutes", "Overtime_Minutes"]:
    emp_summary[c.replace("_Minutes", "_Time")] = emp_summary[c].apply(fmt_minutes)
emp_summary = emp_summary.rename(columns={"Weekly_Off":"Weekly Off", "Half_Present":"Half Present",
    "Weekly_Off_Present":"Weekly Off Present", "Late_Records":"Late Records",
    "Late_Time":"Total Late", "Early_Exit_Records":"Early Exit Records", "Early_Time":"Total Early Exit",
    "Working_Time":"Total Working Time", "Expected_Working_Time":"Total Expected Working Time", "Overtime_Time":"Total Overtime"})
show_cols = ["Employee Code","Employee Name","Present","Half Present","Absent","Weekly Off","Weekly Off Present","Leave","Holiday",
             "Late Records","Total Late","Early Exit Records","Total Early Exit","Total Working Time","Total Expected Working Time","Total Overtime"]
st.dataframe(emp_summary[show_cols].sort_values("Employee Name"), use_container_width=True, hide_index=True)

st.divider()
st.subheader("Individual employee attendance record")
st.caption("Select one employee to view their own attendance totals and every date's shift, punch-in, punch-out, late entry, early exit and working time.")
employee_choices = filtered[["Employee Code", "Employee Name"]].drop_duplicates().sort_values("Employee Name")
if not employee_choices.empty:
    employee_labels = {
        f"{row['Employee Name']} ({row['Employee Code']})": row["Employee Code"]
        for _, row in employee_choices.iterrows()
    }
    chosen_label = st.selectbox("Select employee", list(employee_labels.keys()), key="individual_employee")
    chosen_code = employee_labels[chosen_label]
    one_emp = filtered[filtered["Employee Code"] == chosen_code].copy()
    emp_present = int(one_emp["Status"].isin(["P", "PRESENT"]).sum())
    emp_half = int(one_emp["Status"].isin(["½P", "1/2P", "HP"]).sum())
    emp_absent = int(one_emp["Status"].isin(["A", "ABSENT"]).sum())
    emp_wo = int(one_emp["Status"].isin(["WO", "WOA", "WOP"]).sum())
    emp_leave = int(one_emp["Status"].isin(["L", "LEAVE", "CL", "SL", "EL"]).sum())
    emp_late = one_emp[(one_emp["Status"].isin(["P", "PRESENT"])) & (one_emp["Late By (min)"] > late_threshold)]
    emp_early = one_emp[(one_emp["Status"].isin(["P", "PRESENT"])) & (one_emp["Early By (min)"] > early_threshold)]
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Present", emp_present)
    m2.metric("Half present", emp_half)
    m3.metric("Absent", emp_absent)
    m4.metric("Weekly off", emp_wo)
    m5.metric("Leave", emp_leave)
    m6, m7, m8, m9 = st.columns(4)
    m6.metric("Total working time", fmt_minutes(one_emp["Working Minutes"].sum()))
    m7.metric("Late entries", len(emp_late))
    m8.metric("Total late time", fmt_minutes(int(emp_late["Late By (min)"].sum())))
    m9.metric("Early exits", len(emp_early))
    m10, m11, m12 = st.columns(3)
    m10.metric("Total early-exit time", fmt_minutes(int(emp_early["Early By (min)"].sum())))
    m11.metric("Total overtime", fmt_minutes(int(one_emp["Overtime Minutes"].sum())))
    m12.metric("Total expected working time", fmt_minutes(one_emp["Expected Working Minutes"].sum()))
    individual_view = one_emp.copy()
    individual_view["Date"] = individual_view["Date"].dt.strftime("%d-%b-%Y")
    st.dataframe(individual_view[["Date","Day","Shift","Status","In Time","Out Time",
                                  "Late By","Early By","Working Time","Expected Working Time","Overtime"]].sort_values("Date"),
                 use_container_width=True, hide_index=True)
else:
    st.info("No employee records match the selected filters.")

st.divider()
tab1, tab2, tab3 = st.tabs(["Late entry details", "Early exit details", "Daily attendance register"])
with tab1:
    st.caption("Late entry is taken from the workbook's 'Late By' row, which is calculated against the shift assigned for that date.")
    late_view = late_df.copy()
    late_view["Date"] = late_view["Date"].dt.strftime("%d-%b-%Y")
    st.dataframe(late_view[["Date","Day","Employee Code","Employee Name","Shift","In Time","Late By","Status"]].sort_values(["Date","Employee Name"]), use_container_width=True, hide_index=True)
with tab2:
    st.caption("Early exit is taken from the workbook's 'Early By' row, matched to the assigned shift.")
    early_view = early_df.copy()
    early_view["Date"] = early_view["Date"].dt.strftime("%d-%b-%Y")
    st.dataframe(early_view[["Date","Day","Employee Code","Employee Name","Shift","Out Time","Early By","Status"]].sort_values(["Date","Employee Name"]), use_container_width=True, hide_index=True)
with tab3:
    daily = filtered.copy()
    daily["Date"] = daily["Date"].dt.strftime("%d-%b-%Y")
    st.dataframe(daily[["Date","Day","Employee Code","Employee Name","Shift","Status","In Time","Out Time",
                        "Late By","Early By","Working Time","Expected Working Time","Overtime"]].sort_values(["Date","Employee Name"]),
                 use_container_width=True, hide_index=True)

st.divider()
st.subheader("Download reports")
csv = filtered.copy()
csv["Date"] = csv["Date"].dt.strftime("%Y-%m-%d")
st.download_button("Download daily attendance CSV", csv.to_csv(index=False).encode("utf-8-sig"),
                   "daily_attendance_analysis.csv", "text/csv")
summary_csv = emp_summary[show_cols].to_csv(index=False).encode("utf-8-sig")
st.download_button("Download employee summary CSV", summary_csv, "employee_attendance_summary.csv", "text/csv")

st.info("Important: Working time is calculated from actual punches without break deductions. Expected working time uses assigned shifts, excluding weekly offs, leave and holidays. Late entry and early exit use displayed shift boundaries; overtime and status codes are preserved from the workbook.")

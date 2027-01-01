import hashlib
import faulthandler
faulthandler.enable()
import pandas as pd
import streamlit as st
from engine import apply_thresholds, summarize, employee_summary, daily_view
from safe_loader import read_workbook

st.set_page_config(page_title="Attendance Analyzer", page_icon="🕒", layout="wide")

def read_file(upload):
    content = upload.getvalue()
    identity = (upload.name, hashlib.sha256(content).hexdigest())
    if st.session_state.get("parsed_workbook_id") != identity:
        with st.spinner("Reading attendance workbook..."):
            print("[Attendance] Starting isolated workbook reader", flush=True)
            data = read_workbook(content, upload.name)
            st.session_state["parsed_workbook"] = data
            st.session_state["parsed_workbook_id"] = identity
            print(f"[Attendance] Loaded {len(data)} records", flush=True)
    return st.session_state["parsed_workbook"]

def safe_table(view, key, styler=None):
    if interactive:
        st.dataframe(styler(view) if styler else view, use_container_width=True, hide_index=True)
        return
    page_size = 100
    pages = max(1, (len(view) + page_size - 1) // page_size)
    page = 1
    if pages > 1:
        page = st.number_input("Page (" + str(pages) + " total)", min_value=1,
                               max_value=pages, value=1, key=f"page_{key}")
    part = view.iloc[(page-1)*page_size:page*page_size]
    html = styler(part).hide(axis="index").to_html() if styler else part.to_html(index=False, escape=True)
    st.markdown('<div style="overflow-x:auto;max-height:600px;overflow-y:auto">' + html + '</div>', unsafe_allow_html=True)
    if pages > 1:
        st.caption(f"Showing {(page-1)*page_size+1}–{min(page*page_size,len(view))} of {len(view)} records. Downloads contain all filtered records.")

def metrics(summary, keys, cols=4):
    for i in range(0,len(keys),cols):
        slots = st.columns(cols)
        for slot, key in zip(slots,keys[i:i+cols]):
            slot.metric(key, summary[key])

def csv_bytes(df):
    return df.to_csv(index=False).encode("utf-8-sig")

def render_daily(df, key):
    view = daily_view(df)
    def style_row(row):
        styles = [""]*len(row)
        for key, flag, css in [
            ("Late By",row["Late Record"],"background-color:#fee2e2;color:#991b1b"),
            ("Early By",row["Early Record"],"background-color:#ffedd5;color:#9a3412"),
            ("Difference (Actual - Excel)",row["Duration Discrepancy"],"background-color:#fef3c7;color:#92400e"),
            ("Review",bool(row["Review"]),"background-color:#fef3c7;color:#92400e"),
        ]:
            if flag:
                styles[row.index.get_loc(key)] = css
        return styles
    safe_table(view,key, lambda part: part.style.format(escape="html").apply(style_row,axis=1))
    return view

STATUS_KEYS = ["Present","Half Present","Absent","Weekly Off","Weekly Off Present","Leave","Holiday","Other Status"]
TIME_KEYS = ["Actual Working Time","Excel Working Time","Comparable Difference","Extra After Shift",
             "Late Records","Total Late","Early Exit Records","Total Early Exit",
             "Excel Overtime","Missing Punch Days","Unknown Working Days","Duration Discrepancies"]

st.title("Attendance Analysis Dashboard")
st.caption("Upload the Monthly Detailed Attendance Report. Actual working time is elapsed punch-to-punch time, with no automatic lunch-break deductions.")
upload = st.file_uploader("Upload attendance Excel file",type=["xlsx","xls"])
if upload is None:
    st.session_state.pop("parsed_workbook", None)
    st.session_state.pop("parsed_workbook_id", None)
    st.info("Upload a workbook to view employee-wise and overall attendance records.")
    st.stop()
try:
    data = read_file(upload)
except Exception as exc:
    st.error("Could not read report. The server is still running.")
    st.code(str(exc), language="text")
    st.stop()

with st.sidebar:
    st.header("Filters")
    interactive = st.checkbox("Interactive tables and charts", value=False,
                              help="Optional: enables Arrow-based dataframes and charts. Leave off if your Python process exits unexpectedly.")
    if not interactive:
        st.caption("Compatibility mode: paginated HTML tables, no Arrow rendering.")
    mn,mx = data["Date"].min().date(),data["Date"].max().date()
    dates = st.date_input("Date range",value=(mn,mx),min_value=mn,max_value=mx)
    employees = data[["Employee Code","Employee Name"]].drop_duplicates().sort_values(["Employee Name","Employee Code"])
    labels = dict(zip(employees["Employee Code"],employees["Employee Name"]+" ("+employees["Employee Code"]+")"))
    codes = st.multiselect("Employees",list(labels),default=list(labels),format_func=labels.get)
    statuses = sorted(data["Status"].unique())
    selected = st.multiselect("Status",statuses,default=statuses)
    late = st.number_input("Late entry threshold (minutes)",0,180,0)
    early = st.number_input("Early exit threshold (minutes)",0,180,0)
    tolerance = st.number_input("Duration discrepancy threshold (minutes)",0,120,1)
    st.caption("Records exceeding each threshold are counted; their full deviations are summed. A zero threshold flags any positive deviation.")

filtered = data[data["Employee Code"].isin(codes)&data["Status"].isin(selected)]
if len(dates)==2:
    filtered=filtered[filtered["Date"].dt.date.between(dates[0],dates[1])]
elif len(dates)==1:
    filtered=filtered[filtered["Date"].dt.date==dates[0]]
filtered = apply_thresholds(filtered,late,early,tolerance)
if filtered.empty:
    st.warning("No attendance records match the filters.")
    st.stop()

summary = summarize(filtered)
employees_summary = employee_summary(filtered)
overview, employee, audit = st.tabs(["Overall dashboard","Individual employee","Attendance audit"])
with overview:
    st.subheader("Overall summary")
    metrics({"Employees":filtered["Employee Code"].nunique(),**summary},["Employees","Records",*STATUS_KEYS])
    metrics(summary,TIME_KEYS)
    st.caption("Comparable difference is summed only for days with both actual and Excel durations. Unknown durations are excluded from actual totals.")
    left,right=st.columns(2)
    with left:
        st.subheader("Attendance status")
        counts = filtered["Status"].value_counts()
        if interactive:
            st.bar_chart(counts)
        else:
            for status, count in counts.items():
                st.progress(float(count/len(filtered)), text=f"{status}: {count:,} records")
    with right:
        st.subheader("Working time comparison (hours)")
        work = filtered.groupby("Employee Code")[["Working Seconds","Excel Working Seconds"]].sum(min_count=1)/3600
        work = work.rename(columns={"Working Seconds":"Actual","Excel Working Seconds":"Excel"})
        if interactive:
            st.bar_chart(work)
        else:
            safe_table(work.round(2).reset_index(), "work_hours")
    st.subheader("Employee-wise summary")
    safe_table(employees_summary,"employee_summary")
    st.download_button("Download employee summary CSV",csv_bytes(employees_summary),"employee_attendance_summary.csv","text/csv")

with employee:
    st.subheader("Employee attendance record")
    choices = list(dict.fromkeys(filtered.sort_values("Employee Name")["Employee Code"]))
    code = st.selectbox("Select employee",choices,format_func=labels.get)
    individual = filtered[filtered["Employee Code"]==code]
    individual_summary=summarize(individual)
    metrics(individual_summary,STATUS_KEYS)
    metrics(individual_summary,TIME_KEYS)
    st.subheader("Daily attendance")
    st.caption("Red: late entry. Orange: early exit. Yellow: discrepancy or review required. N/A means the calculation could not be made or does not apply.")
    individual_view=render_daily(individual,"individual")
    st.download_button("Download selected employee daily CSV",csv_bytes(individual_view),f"employee_{code}_attendance.csv","text/csv")
    st.download_button("Download selected employee summary CSV",csv_bytes(employee_summary(individual)),f"employee_{code}_summary.csv","text/csv")

with audit:
    late_tab,early_tab,delta_tab,review_tab,all_tab=st.tabs(["Late entries","Early exits","Duration discrepancies","Review / missing punches","Daily register"])
    for i,(tab,subset) in enumerate([(late_tab,filtered[filtered["Late Record"]]),
                       (early_tab,filtered[filtered["Early Record"]]),
                       (delta_tab,filtered[filtered["Duration Discrepancy"]]),
                       (review_tab,filtered[filtered["Review"].ne("")]),
                       (all_tab,filtered)]):
        with tab:
            st.caption(f"{len(subset):,} records")
            if subset.empty:
                st.info("No matching records.")
            else:
                render_daily(subset, f"audit_{i}")
    st.download_button("Download daily attendance CSV",csv_bytes(daily_view(filtered)),"daily_attendance_analysis.csv","text/csv")
    st.download_button("Download discrepancy CSV",csv_bytes(daily_view(filtered[filtered["Duration Discrepancy"]])),"duration_discrepancies.csv","text/csv")
    st.download_button("Download review CSV",csv_bytes(daily_view(filtered[filtered["Review"].ne("")])),"attendance_review.csv","text/csv")

st.divider()
st.caption("Calculation notes: actual working time = exit minus entry; late/early are independently calculated from the displayed fixed shift. The Excel status and overtime remain source values. Extra after shift is not approved overtime. The report uses 00:00 as a missing-punch marker; exact midnight punches cannot be distinguished from missing data. Overnight shifts are aligned to their displayed boundaries. Ambiguous punch order and flexible/unknown shifts are flagged rather than guessed.")

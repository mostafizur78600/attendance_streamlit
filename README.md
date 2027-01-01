# Attendance Analyzer (Streamlit)

## Run locally

1. Install Python 3.10 or newer.
2. Open a terminal in this project folder.
3. Create and activate a virtual environment (recommended).
4. Install dependencies:

```bash
pip install -r requirements.txt
```

5. Start the application:

```bash
streamlit run app.py
```

6. Open the local URL shown in the terminal (usually http://localhost:8501).
7. Upload the monthly detailed attendance Excel workbook (.xlsx).

## Features

- Reads employee blocks from the Monthly Detailed Attendance Report format.
- Uses each day's assigned shift, in-time and out-time to recalculate late entry and early exit; reads T Duration and overtime from the workbook.
- Overall totals: present, absent, weekly off, leave/holiday, working time, late records/time, early-exit records/time and overtime.
- Employee-wise attendance and working-time summary.
- Date, employee, and status filters.
- Separate late-entry, early-exit and daily attendance tables.
- CSV downloads for daily records and employee summary.

## Calculation note

Late By and Early By are recalculated from the displayed shift and actual punch times. For a 10:30-18:30 shift, a 10:40 punch-in is 10 minutes late and an 18:00 punch-out is 30 minutes early. An 18:31 punch-out is not early. Overnight shifts are supported. The workbook's own Late By and Early By rows are intentionally ignored because they may use different configured shift boundaries.

Status codes are preserved from the source workbook. Common codes counted are P (present), A (absent), WO/WOA (weekly off), L/CL/SL/EL (leave), and H/HO (holiday). If your organisation uses other codes, they remain visible in the daily register but are not automatically assigned to one of those categories.

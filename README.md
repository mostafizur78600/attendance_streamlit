# Attendance Analyzer - corrected working time

## Run locally (Windows / Linux)
Extract the ZIP, open a terminal in the attendance_analyzer folder, and run:

    pip install -r requirements.txt
    streamlit run app.py

Upload the Monthly Detailed Attendance Report (.xlsx or .xls). No data is bundled.

## Views
- Overall dashboard, employee summary, individual employee dashboard, daily records
- Late entries, early exits, duration discrepancies, missing punch / review records
- Date, employee-code, status and threshold filters
- Download employee summary, individual daily records, daily register and audit CSVs

## Calculation rules
All arithmetic is in exact seconds, and durations display HH:MM:SS (hours may exceed 24).
- Actual working time = exit minus entry; no lunch breaks, caps or grace deductions.
- Late = max(0, entry - shift start); early = max(0, shift end - exit).
- Each deviation is computed independently, even if the other punch is missing.
- Thresholds are strict: count records greater than the threshold, then sum their full deviations.
- Shifts ending at 24:00 and overnight ranges such as 22:00PM-06:00AM are supported. Punches are aligned to the nearest respective overnight shift boundary; clock-only data cannot resolve every unusual multi-day or misordered punch. Invalid/ambiguous punch pairs are flagged and excluded from actual hours.
- 00:00 / 00:00:00 are treated as missing because this report uses them as placeholders. A genuine exact-midnight punch cannot be distinguished from a missing value in this format.
- Present/half-present/weekly-off-present rows lacking a punch are flagged, as are any incomplete pairs on other statuses. Both missing on ordinary absence/off days is not a missing-punch issue. Flexible and unknown shifts have no late/early calculation.
- Excel T Duration, late/early and overtime are preserved for audit. Extra time after shift is not authorized overtime.
- Difference = actual - Excel duration. Default discrepancy threshold is more than one minute, to avoid flagging most small source rounding differences. Set to 0 to show every difference.
- Monthly actual totals exclude unavailable punch-pair durations. Comparable difference only sums rows with both values. Weekly Off includes WOP/WOA, with WOP shown separately as a subset. Status counts are not recalculated.
- Actual working time is elapsed presence, not verified productive or paid time.

## Tests
Run `python -m unittest -v test_engine.py`. To verify a real report:
`python verify_workbook.py "Monthly_DetailedReportForEmployee.xlsx"`

## Compatibility fix for silent exits on Windows

Use Python 3.12 (64-bit recommended) in a new virtual environment, and install
the requirements. Do not reuse an environment suspected of having incompatible
native packages. On PowerShell:

    py -3.12 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt
    python -m pip check
    python -X faulthandler -m streamlit run app.py --server.address=127.0.0.1 --server.headless=true --server.fileWatcherType=none

Open http://localhost:8501. Keep this terminal open. Alternatively, run
`run_windows.ps1` from the activated environment.

Excel parsing uses a separate Python process with fault handling enabled.
A failed worker's exit code and traceback (if available) are shown in the app,
rather than terminating the server. Repeated filter changes reuse parsed data
in session state without using Streamlit's data-cache serializer.
Compatibility mode is enabled by default: paginated HTML tables and progress
bars instead of Arrow-backed dataframes and charts. Enable interactive tables
and charts only after verifying the app works normally. CSV downloads always
contain the entire selected dataset.

To diagnose independently of Streamlit:
    python -X faulthandler verify_workbook.py "Monthly_DetailedReportForEmployee.xlsx"

If the Streamlit process itself terminates, record its PowerShell exit code
immediately with `$LASTEXITCODE` and share the console output, Python version
(`python --version`) and package list (`python -m pip freeze`).

The exact cause of the original silent exit was not reproduced on Linux.

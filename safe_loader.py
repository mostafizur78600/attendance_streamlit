"""Run workbook parsing outside the Streamlit server; never unpickle uploads."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path
import pandas as pd

def read_workbook(content, filename, timeout=180):
    suffix = Path(filename).suffix.lower()
    if suffix not in {".xls", ".xlsx"}:
        raise ValueError("Please choose an XLS or XLSX file.")
    worker = Path(__file__).resolve().with_name("workbook_worker.py")
    with tempfile.TemporaryDirectory(prefix="attendance-") as tmp:
        source = Path(tmp) / ("upload" + suffix)
        result = Path(tmp) / "result.json"
        source.write_bytes(content)
        try:
            process = subprocess.run(
                [sys.executable, "-X", "faulthandler", str(worker), str(source), str(result)],
                cwd=str(worker.parent), capture_output=True, timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("Excel processing exceeded the time limit. Check the workbook or try a smaller report.") from exc
        if process.returncode != 0:
            code = process.returncode
            details = process.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"Excel reader exited with code {code} (0x{code & 0xffffffff:08X}).\n{details[-6000:]}")
        if not result.is_file():
            raise RuntimeError("Excel reader did not return attendance records.")
        payload = json.loads(result.read_text(encoding="utf-8"))
    data = pd.DataFrame(payload["data"], columns=payload["columns"])
    data["Date"] = pd.to_datetime(data["Date"])
    # Keep numeric columns numeric even when a report has only missing values.
    for column in data.columns:
        if column.endswith(" Seconds"):
            data[column] = pd.to_numeric(data[column], errors="coerce")
    return data

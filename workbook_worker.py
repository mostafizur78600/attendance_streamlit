"""Isolated Excel reader. Any native failure affects only this process."""
from pathlib import Path
import sys
import faulthandler
faulthandler.enable()
from engine import load_workbook

def main():
    source, target = map(Path, sys.argv[1:3])
    data, _ = load_workbook(source)
    target.write_text(data.to_json(orient="split", date_format="iso"), encoding="utf-8")

if __name__ == "__main__":
    main()

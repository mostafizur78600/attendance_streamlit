$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$env:PYTHONFAULTHANDLER = "1"
python -X faulthandler -m streamlit run app.py --server.address=127.0.0.1 --server.port=8501 --server.headless=true --server.fileWatcherType=none
if ($LASTEXITCODE -ne 0) {
    Write-Host "Streamlit exited with code $LASTEXITCODE"
}

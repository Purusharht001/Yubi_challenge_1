# Bond Pricing Engine — Frontend Workbench

All UI assets live in `Frontend/` and connect to the Python backend (`yubi-challenge-1/src/bond_engine/api.py`) over REST/JSON.

## Run Locally

1. **Start the Backend API** (from `yubi-challenge-1/`):
   ```powershell
   $env:PYTHONPATH="src"
   python -m bond_engine.api --port 8000
   ```
2. **Start the Frontend** (from `Frontend/`):
   ```powershell
   python -m http.server 3000
   ```
3. Open `http://127.0.0.1:3000` in your browser.


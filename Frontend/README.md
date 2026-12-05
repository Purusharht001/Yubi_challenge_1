# Yubi Fixed-Income Valuation Desk — Frontend UI

Editorial institutional fintech UI built with **Vite + Tailwind CSS v4** using the OKLCH design system (`Plus Jakarta Sans`, `Lora`, `IBM Plex Mono`).

## Run Locally

1. **Start the Backend API** (from `yubi-challenge-1/`):
   ```powershell
   $env:PYTHONPATH="src"
   python -m bond_engine.api --port 8000
   ```
2. **Start the Frontend** (from `Frontend/`):
   ```powershell
   npm install
   npm run dev
   ```
3. Open `http://localhost:3000` (Vite proxies `/api/*` to `http://127.0.0.1:8000`).

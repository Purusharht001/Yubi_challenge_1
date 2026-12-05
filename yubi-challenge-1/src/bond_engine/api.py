"""Lightweight stdlib HTTP JSON API exposing the bond pricing engine to the Frontend UI."""

from __future__ import annotations

import argparse
import json
import sys
from decimal import DecimalException
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from bond_engine.curve import DomainError
from bond_engine.models import PricingInput
from bond_engine.pricer import price_bond
from bond_engine.runner import (
    load_pricing_inputs,
    price_batch,
    run_benchmark,
    verify_runtime_invariants,
)

DEFAULT_SAMPLE_PATH = Path(__file__).resolve().parents[2] / "data" / "sample_bonds.json"


MAX_BODY_BYTES = 10 * 1024 * 1024  # 10 MiB
MAX_BATCH_SIZE = 10000


class BondAPIHandler(BaseHTTPRequestHandler):
    """Thread-safe JSON API handler with CORS support."""

    server_version = "YubiBondEngineAPI/1.0"

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> Any:
        raw_len = self.headers.get("Content-Length", "0")
        try:
            length = int(raw_len)
        except ValueError as exc:
            raise ValueError("Invalid Content-Length header.") from exc
        if length < 0 or length > MAX_BODY_BYTES:
            raise ValueError(f"Content-Length must be between 0 and {MAX_BODY_BYTES} bytes.")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/api/health":
            self._send_json(HTTPStatus.OK, {"status": "ok", "engine": "yubi-bond-engine", "precision": 28})
            return

        if self.path == "/api/samples":
            try:
                inputs = load_pricing_inputs(DEFAULT_SAMPLE_PATH)
                results = price_batch(inputs, workers=1)
                inv = verify_runtime_invariants(inputs, results)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "samples": [
                            {
                                "input": inp.model_dump(mode="json"),
                                "result": res.model_dump(mode="json"),
                            }
                            for inp, res in zip(inputs, results, strict=True)
                        ],
                        "invariants": inv,
                    },
                )
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {self.path}"})

    def do_POST(self) -> None:  # noqa: N802
        try:
            payload = self._read_json_body()
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid JSON body: {exc}"})
            return

        if self.path == "/api/price":
            try:
                pricing_input = PricingInput.model_validate(payload)
                result = price_bond(pricing_input)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "result": result.model_dump(mode="json"),
                        "accounting_identity_ok": (
                            result.clean_price + result.accrued_interest == result.dirty_price
                        ),
                    },
                )
            except ValidationError as exc:
                self._send_json(
                    HTTPStatus.UNPROCESSABLE_ENTITY,
                    {"error": "Validation failed", "details": exc.errors()},
                )
            except (DomainError, ValueError, DecimalException) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        if self.path == "/api/batch":
            try:
                raw_items = payload.get("bonds", payload) if isinstance(payload, dict) else payload
                if not isinstance(raw_items, list) or not raw_items:
                    raise ValueError("Expected non-empty list of bond inputs or {'bonds': [...]}.")
                if len(raw_items) > MAX_BATCH_SIZE:
                    raise ValueError(f"Batch size exceeds maximum limit of {MAX_BATCH_SIZE}.")
                inputs = [PricingInput.model_validate(item) for item in raw_items]
                results = price_batch(inputs, workers=1)
                inv = verify_runtime_invariants(inputs, results)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "results": [r.model_dump(mode="json") for r in results],
                        "invariants": inv,
                    },
                )
            except ValidationError as exc:
                self._send_json(
                    HTTPStatus.UNPROCESSABLE_ENTITY,
                    {"error": "Validation failed", "details": exc.errors()},
                )
            except (DomainError, ValueError, AssertionError, DecimalException) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        if self.path == "/api/bench":
            try:
                count = int(payload.get("count", 1000))
                if not (10 <= count <= 20000):
                    raise ValueError("Benchmark count must be between 10 and 20000.")
                workers = int(payload.get("workers", 1))
                metrics = run_benchmark(count=count, workers=max(1, min(workers, 4)))
                self._send_json(HTTPStatus.OK, {"benchmark": metrics})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {self.path}"})

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Keep server stdout clean
        return


def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    server = ThreadingHTTPServer((host, port), BondAPIHandler)
    print(f"Yubi Bond Engine API listening on http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down API server.")
    finally:
        server.server_close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Yubi Bond Pricing Engine HTTP API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)
    serve(host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())


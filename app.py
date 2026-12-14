"""Dashboard Live de NPS — CS Ops Tech Test (Python stdlib + Flask)."""

from __future__ import annotations

import base64
import calendar
import csv
import io
import json
import os
import random
import re
from collections import defaultdict
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib import error as urllib_error
from urllib import request as urllib_request

from flask import Flask, Response, jsonify, render_template, request

DEFAULT_API_URL = "https://cs-ops-nps-api-ac572aeef45a.herokuapp.com/nps"
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MONTH_PT = {
    1: "Jan", 2: "Fev", 3: "Mar", 4: "Abr", 5: "Mai", 6: "Jun",
    7: "Jul", 8: "Ago", 9: "Set", 10: "Out", 11: "Nov", 12: "Dez",
}
SCORE_KEYS = ("score", "nps_score", "npsscore", "nps_value", "nota", "rating", "grade", "value", "nps")
DATE_KEYS = (
    "response date", "date", "created_at", "createdat", "submitted_at", "submittedat",
    "responded_at", "respondedat", "survey_date", "surveydate", "timestamp", "data",
)
ENVELOPE_KEYS = ("data", "results", "responses", "nps", "items", "surveys")


def load_env(path: Path | None = None) -> None:
    """Carrega variáveis de .env sem depender de bibliotecas externas."""
    env_path = path or (Path(__file__).resolve().parent / ".env")
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key.strip():
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


# --- Dados simulados (fallback enquanto a API oficial retorna HTTP 503) ---

def generate_mock_data(seed: int = 42) -> list[dict[str, Any]]:
    """Gera 360 respostas determinísticas de Jan/2025 a Jun/2026 (18 meses / 6 quarters)."""
    profiles = (
        (2025, 1, 18, (0.50, 0.30, 0.20)), (2025, 2, 19, (0.52, 0.30, 0.18)), (2025, 3, 20, (0.55, 0.28, 0.17)),
        (2025, 4, 20, (0.48, 0.28, 0.24)), (2025, 5, 21, (0.54, 0.28, 0.18)), (2025, 6, 19, (0.60, 0.25, 0.15)),
        (2025, 7, 20, (0.66, 0.22, 0.12)), (2025, 8, 21, (0.68, 0.21, 0.11)), (2025, 9, 20, (0.70, 0.20, 0.10)),
        (2025, 10, 22, (0.72, 0.18, 0.10)), (2025, 11, 21, (0.74, 0.17, 0.09)), (2025, 12, 20, (0.75, 0.16, 0.09)),
        (2026, 1, 20, (0.78, 0.15, 0.07)), (2026, 2, 19, (0.79, 0.14, 0.07)), (2026, 3, 21, (0.81, 0.13, 0.06)),
        (2026, 4, 20, (0.82, 0.12, 0.06)), (2026, 5, 20, (0.83, 0.12, 0.05)), (2026, 6, 19, (0.84, 0.11, 0.05)),
    )
    rng = random.Random(seed)
    rows: list[dict[str, Any]] = []
    for year, month, count, weights in profiles:
        max_day = calendar.monthrange(year, month)[1]
        for _ in range(count):
            group = rng.choices(("promoter", "passive", "detractor"), weights=weights, k=1)[0]
            if group == "promoter":
                score = rng.choice((9, 10))
            elif group == "passive":
                score = rng.choice((7, 8))
            else:
                score = rng.randint(0, 6)
            rows.append({"date": date(year, month, rng.randint(1, max_day)).isoformat(), "score": score})
    return rows


# --- Cliente HTTP (Basic Auth) e normalização ---

def parse_date(value: Any) -> date | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)):
        try:
            ts = value / 1000.0 if abs(value) > 1e11 else float(value)
            return datetime.fromtimestamp(ts, tz=timezone.utc).date()
        except (OSError, OverflowError, ValueError):
            return None
    if not isinstance(value, str) or not value.strip():
        return None

    text = value.strip()
    try:
        return datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith("Z") else text).date()
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S %z", "%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    try:
        return parsedate_to_datetime(text).date()
    except (TypeError, ValueError, IndexError):
        return None


def parse_score(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(str(value).strip())
    except ValueError:
        return None
    if not num.is_integer():
        return None
    score = int(num)
    return score if 0 <= score <= 10 else None


def normalize_records(payload: Any) -> list[dict[str, Any]]:
    raw_items: list[dict[str, Any]] | None = None
    if isinstance(payload, list):
        raw_items = [x for x in payload if isinstance(x, dict)]
    elif isinstance(payload, dict):
        for key in ENVELOPE_KEYS:
            if isinstance(payload.get(key), list):
                raw_items = [x for x in payload[key] if isinstance(x, dict)]
                break
    if raw_items is None:
        raise ValueError("Payload JSON inválido: lista de respostas não encontrada.")

    records: list[dict[str, Any]] = []
    for item in raw_items:
        lowered = {str(k).lower(): v for k, v in item.items()}
        raw_score = next((lowered[k] for k in SCORE_KEYS if lowered.get(k) is not None), None)
        raw_date = next((lowered[k] for k in DATE_KEYS if lowered.get(k) is not None), None)
        score = parse_score(raw_score)
        dt = parse_date(raw_date)
        if score is not None and dt is not None:
            records.append({"date": dt, "score": score})

    if raw_items and not records:
        raise ValueError("Nenhum registro correspondeu aos campos esperados de nota/data.")

    records.sort(key=lambda r: r["date"])
    return records


def _safe_timeout() -> int:
    try:
        val = int(os.getenv("NPS_API_TIMEOUT", "10"))
        return val if val > 0 else 10
    except ValueError:
        return 10


def fetch_nps_data(mode_override: str | None = None) -> dict[str, Any]:
    """Busca /nps via Basic Auth; em modo auto usa fallback simulado se o endpoint falhar."""
    url = os.getenv("NPS_API_URL", DEFAULT_API_URL).strip() or DEFAULT_API_URL
    user = os.getenv("NPS_API_USER", "user").strip() or "user"
    password = os.getenv("NPS_API_PASSWORD", "")
    timeout = _safe_timeout()
    mode = (mode_override or os.getenv("NPS_DATA_MODE", "auto")).strip().lower()
    fetched_at = datetime.now(timezone.utc).isoformat()

    if mode == "mock":
        return {"records": normalize_records(generate_mock_data()), "source": "mock", "fetched_at": fetched_at, "api_error": None}

    token = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
    req = urllib_request.Request(url, headers={"Authorization": f"Basic {token}", "Accept": "application/json"})

    try:
        with urllib_request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        records = normalize_records(payload)
        return {"records": records, "source": "live", "fetched_at": fetched_at, "api_error": None}
    except urllib_error.HTTPError as exc:
        api_error = f"HTTP {exc.code} {exc.reason}".strip()
        exc.close()
    except Exception as exc:  # noqa: BLE001
        api_error = str(exc)

    if mode == "live":
        raise RuntimeError(f"Falha ao consultar API live ({api_error}).")

    return {"records": normalize_records(generate_mock_data()), "source": "mock_fallback", "fetched_at": fetched_at, "api_error": api_error}


# --- Cálculo de NPS (RD Station), filtros e agregações ---

def classify_score(score: int) -> str:
    if score >= 9:
        return "promoter"
    if score >= 7:
        return "passive"
    return "detractor"


def classify_zone(nps: float | None) -> tuple[str, str]:
    if nps is None:
        return "no_data", "Sem dados"
    if nps >= 75:
        return "excellence", "Zona de Excelência"
    if nps >= 50:
        return "quality", "Zona de Qualidade"
    if nps >= 0:
        return "improvement", "Zona de Aperfeiçoamento"
    return "critical", "Zona Crítica"


def calculate_nps(records: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(records)
    if total == 0:
        return {
            "nps": None, "zone": "no_data", "zone_label": "Sem dados",
            "total_responses": 0, "promoters": 0, "passives": 0, "detractors": 0,
            "promoters_pct": 0.0, "passives_pct": 0.0, "detractors_pct": 0.0,
        }

    promoters = sum(1 for r in records if r["score"] >= 9)
    passives = sum(1 for r in records if 7 <= r["score"] <= 8)
    detractors = total - promoters - passives
    nps = round(((promoters - detractors) / total) * 100, 1)
    zone, zone_label = classify_zone(nps)

    return {
        "nps": nps,
        "zone": zone,
        "zone_label": zone_label,
        "total_responses": total,
        "promoters": promoters,
        "passives": passives,
        "detractors": detractors,
        "promoters_pct": round((promoters / total) * 100, 1),
        "passives_pct": round((passives / total) * 100, 1),
        "detractors_pct": round((detractors / total) * 100, 1),
    }


def aggregate_records(records: list[dict[str, Any]], granularity: str = "month") -> list[dict[str, Any]]:
    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    labels: dict[str, str] = {}

    for rec in records:
        dt: date = rec["date"]
        if granularity == "month":
            key = f"{dt.year:04d}-{dt.month:02d}"
            labels[key] = f"{MONTH_PT[dt.month]}/{dt.year}"
        else:
            q = (dt.month - 1) // 3 + 1
            key = f"{dt.year:04d}-Q{q}"
            labels[key] = f"Q{q} {dt.year}"
        buckets[key].append(rec)

    return [{"period": k, "label": labels[k], **calculate_nps(buckets[k])} for k in sorted(buckets)]


def build_summary(
    records: list[dict[str, Any]],
    start_date: date | None = None,
    end_date: date | None = None,
    granularity: str = "month",
) -> dict[str, Any]:
    available = (
        {"min_date": records[0]["date"].isoformat(), "max_date": records[-1]["date"].isoformat()}
        if records else {"min_date": None, "max_date": None}
    )
    filtered = [
        r for r in records
        if (start_date is None or r["date"] >= start_date) and (end_date is None or r["date"] <= end_date)
    ]
    counts = {s: 0 for s in range(11)}
    for r in filtered:
        counts[r["score"]] += 1

    return {
        "overall": calculate_nps(filtered),
        "series": aggregate_records(filtered, granularity),
        "score_distribution": [{"score": s, "count": counts[s], "category": classify_score(s)} for s in range(11)],
        "granularity": granularity,
        "applied_filters": {
            "start_date": start_date.isoformat() if start_date else None,
            "end_date": end_date.isoformat() if end_date else None,
        },
        "available_range": available,
    }


# --- Aplicação Flask ---

load_env()
app = Flask(__name__)


def _parse_params() -> tuple[str, date | None, date | None, str | None]:
    granularity = (request.args.get("granularity") or "month").strip().lower()
    if granularity not in {"month", "quarter"}:
        raise ValueError("granularity deve ser 'month' ou 'quarter'.")

    def _iso(name: str) -> date | None:
        raw = (request.args.get(name) or "").strip()
        if not raw:
            return None
        if not ISO_DATE_RE.match(raw):
            raise ValueError(f"{name} deve estar no formato YYYY-MM-DD.")
        return date.fromisoformat(raw)

    start_dt, end_dt = _iso("start_date"), _iso("end_date")
    if start_dt and end_dt and start_dt > end_dt:
        raise ValueError("start_date não pode ser maior que end_date.")

    mode = (request.args.get("mode") or "").strip().lower() or None
    if mode and mode not in {"auto", "live", "mock"}:
        raise ValueError("mode deve ser 'auto', 'live' ou 'mock'.")

    return granularity, start_dt, end_dt, mode


def _load_summary():
    try:
        granularity, start_dt, end_dt, mode = _parse_params()
    except ValueError as exc:
        return None, (jsonify({"error": str(exc)}), 400)

    try:
        fetched = fetch_nps_data(mode_override=mode)
    except RuntimeError as exc:
        return None, (jsonify({"error": str(exc)}), 502)

    summary = build_summary(fetched["records"], start_dt, end_dt, granularity)
    summary["meta"] = {
        "source": fetched["source"],
        "fetched_at": fetched["fetched_at"],
        "api_error": fetched["api_error"],
    }
    return summary, None


@app.get("/")
def index() -> str:
    return render_template("index.html")


@app.get("/health")
def health():
    return jsonify({"status": "ok", "data_mode": os.getenv("NPS_DATA_MODE", "auto")}), 200


@app.get("/api/nps")
def api_nps():
    summary, err = _load_summary()
    if err:
        return err
    resp = jsonify(summary)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/api/nps/export.csv")
def api_nps_csv():
    summary, err = _load_summary()
    if err:
        return err

    granularity = summary["granularity"]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "period", "label", "total_responses",
        "promoters", "promoters_pct", "passives", "passives_pct",
        "detractors", "detractors_pct", "nps", "zone_label",
    ])
    for row in summary["series"]:
        writer.writerow([
            row["period"], row["label"], row["total_responses"],
            row["promoters"], row["promoters_pct"],
            row["passives"], row["passives_pct"],
            row["detractors"], row["detractors_pct"],
            "" if row["nps"] is None else row["nps"], row["zone_label"],
        ])
    return Response(
        buf.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f"attachment; filename=nps_{granularity}.csv",
            "Cache-Control": "no-store",
        },
    )


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, threaded=True)

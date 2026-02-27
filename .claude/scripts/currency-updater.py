#!/usr/bin/env python3
"""
Currency rate updater for Obsidian subscription tracker.
Fetches current exchange rates and updates Assets/CurrencyRates.md frontmatter.

Uses free API: https://open.er-api.com/v6/latest/USD (no key required)
Fallback: https://api.exchangerate-api.com/v4/latest/USD (no key required)

Usage:
  python3 currency-updater.py --project-dir /path/to/vault
  python3 currency-updater.py --project-dir /path/to/vault --hook-input /tmp/hook.json --async
"""

import argparse
import json
import os
import sys
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import URLError

# Currencies to track (must match what Subscriptions.base expects)
CURRENCIES = ["THB", "VND"]

# APIs to try (free, no key)
RATE_APIS = [
    "https://open.er-api.com/v6/latest/USD",
    "https://api.exchangerate-api.com/v4/latest/USD",
]

CURRENCY_RATES_PATH = "Assets/CurrencyRates.md"
STATE_FILE = ".claude/state/currency-updater-state.json"

# Don't update more than once per hour
MIN_UPDATE_INTERVAL_SECONDS = 3600


def fetch_rates() -> dict[str, float]:
    """Fetch USD-based exchange rates from free APIs."""
    for api_url in RATE_APIS:
        try:
            req = Request(api_url, headers={"User-Agent": "ObsidianCurrencyUpdater/1.0"})
            with urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode())
                rates = data.get("rates", {})
                result = {}
                for currency in CURRENCIES:
                    if currency in rates:
                        # We need 1 unit of foreign currency in USD
                        # API gives: 1 USD = X foreign
                        # We need: 1 foreign = 1/X USD
                        result[currency] = round(1 / rates[currency], 8)
                if result:
                    return result
        except (URLError, json.JSONDecodeError, KeyError, ZeroDivisionError) as e:
            print(f"[currency-updater] API {api_url} failed: {e}", file=sys.stderr)
            continue
    return {}


def read_current_rates(filepath: Path) -> dict:
    """Read current CurrencyRates.md frontmatter."""
    if not filepath.exists():
        return {}
    content = filepath.read_text(encoding="utf-8")
    # Parse YAML frontmatter between ---
    match = re.match(r"^---\n(.*?)\n---", content, re.DOTALL)
    if not match:
        return {}
    frontmatter = {}
    for line in match.group(1).strip().split("\n"):
        if ":" in line:
            key, value = line.split(":", 1)
            key = key.strip()
            value = value.strip().strip('"')
            frontmatter[key] = value
    return frontmatter


def write_rates(filepath: Path, rates: dict[str, float]):
    """Write updated rates to CurrencyRates.md."""
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    lines = [
        "---",
        "type: currency-rates",
        f'updated: "{today}"',
        "USD: 1",
    ]
    for currency in CURRENCIES:
        if currency in rates:
            # Use fixed-point notation (avoid scientific notation like 3.839e-05)
            lines.append(f"{currency}: {rates[currency]:.8f}")
    lines.append("---")
    lines.append("")  # trailing newline
    filepath.write_text("\n".join(lines), encoding="utf-8")


def should_update(state_file: Path) -> bool:
    """Check if enough time has passed since last update."""
    if not state_file.exists():
        return True
    try:
        state = json.loads(state_file.read_text())
        last_update = state.get("last_update", 0)
        elapsed = datetime.now(timezone.utc).timestamp() - last_update
        return elapsed >= MIN_UPDATE_INTERVAL_SECONDS
    except (json.JSONDecodeError, KeyError):
        return True


def save_state(state_file: Path):
    """Save update timestamp to state file."""
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state = {"last_update": datetime.now(timezone.utc).timestamp()}
    state_file.write_text(json.dumps(state), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Update currency rates for Obsidian")
    parser.add_argument("--project-dir", required=True, help="Path to Obsidian vault")
    parser.add_argument("--hook-input", help="Path to hook input JSON (temp file)")
    parser.add_argument("--async", dest="is_async", action="store_true", help="Running in async mode")
    args = parser.parse_args()

    project_dir = Path(args.project_dir)
    rates_file = project_dir / CURRENCY_RATES_PATH
    state_file = project_dir / STATE_FILE

    # Clean up temp file if provided
    if args.hook_input:
        try:
            os.unlink(args.hook_input)
        except OSError:
            pass

    # Check if update is needed
    if not should_update(state_file):
        print("[currency-updater] Skipping, updated recently", file=sys.stderr)
        return

    # Fetch new rates
    print("[currency-updater] Fetching exchange rates...", file=sys.stderr)
    rates = fetch_rates()
    if not rates:
        print("[currency-updater] Failed to fetch rates from all APIs", file=sys.stderr)
        return

    # Check if rates actually changed
    current = read_current_rates(rates_file)
    changed = False
    for currency, rate in rates.items():
        current_rate = current.get(currency)
        if current_rate is None or abs(float(current_rate) - rate) > 0.000001:
            changed = True
            break

    if not changed:
        print("[currency-updater] Rates unchanged, skipping write", file=sys.stderr)
        save_state(state_file)
        return

    # Write updated rates
    write_rates(rates_file, rates)
    save_state(state_file)
    print(f"[currency-updater] Updated rates: {rates}", file=sys.stderr)


if __name__ == "__main__":
    main()

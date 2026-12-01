"""End-to-end check of a running stack (after `make quickstart`).

Calls the real API like the frontend does and fails unless it returns ranked
Berlin restaurants, some of them carrying the NLP bonus from the review seed
(so the whole chain ran: storage → Spark → PostGIS → seed → API). Also checks
that the Streamlit UI is up. Standard library only (uses certifi's certificates when installed).

Usage:
    make e2e-check                                   # local stack
    make demo-check DEMO_API=https://… DEMO_UI=https://…   # hosted demo
    python3 infra/e2e_check.py --api URL --ui URL [--timeout 120] [--skip-ui]
"""

import argparse
import json
import ssl
import sys
import time
import urllib.request

try:  # python.org builds on macOS ship without root certificates
    import certifi
    SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    SSL_CONTEXT = ssl.create_default_context()

PAYLOAD = {
    "answers": {
        "q1_occasion": "date_night",
        "q2_meal_time": ["dinner"],
        "q3_priority": "atmosphere",
        "q4_budget": ["mid_range"],
        "q5_adventurousness": "familiar",
        "q6_dietary": ["none"],
    },
    "lat": 52.4839,  # HWR Berlin campus
    "lng": 13.3434,
    "radius_km": 3,
    "meals": ["Dinner"],
}


def get(url: str, deadline: float) -> bytes:
    """GET, retrying until the deadline: services may still be starting (or,
    on free hosting, waking up from sleep)."""
    while True:
        try:
            with urllib.request.urlopen(url, timeout=30, context=SSL_CONTEXT) as response:
                return response.read()
        except OSError:
            if time.monotonic() > deadline:
                raise
            time.sleep(3)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--ui", default="http://localhost:8501")
    parser.add_argument("--timeout", type=float, default=60,
                        help="Seconds to wait for services to come up (cold starts)")
    parser.add_argument("--skip-ui", action="store_true", help="Only check the API")
    args = parser.parse_args()
    deadline = time.monotonic() + args.timeout

    get(f"{args.api}/health", deadline)
    request = urllib.request.Request(
        f"{args.api}/recommend",
        data=json.dumps(PAYLOAD).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=60, context=SSL_CONTEXT) as response:
        body = json.load(response)

    results = body["results"]
    with_bonus = sum(r["nlp_bonus"] > 0 for r in results)
    print(f"mood={body['mood']} results={len(results)} with_nlp_bonus={with_bonus}")
    for r in results[:5]:
        print(f"  #{r['rank']} {r['restaurant_name']} ({r['distance_m']:.0f} m) "
              f"score={r['composite_score']}")

    errors = []
    if body["mood"] != "romantic":
        errors.append(f"expected mood 'romantic', got {body['mood']!r}")
    if len(results) < 10:
        errors.append(f"expected at least 10 results, got {len(results)}")
    if with_bonus == 0:
        errors.append("no result has an NLP bonus: was the review seed loaded?")
    sample = json.loads(get(f"{args.api}/sample", deadline))
    if len(sample["restaurants"]) != 10 or len(sample["reviews"]) != 10:
        errors.append("GET /sample didn't return 10 restaurants and 10 reviews")
    if not args.skip_ui and get(f"{args.ui}/_stcore/health", deadline).strip() != b"ok":
        errors.append("Streamlit health check failed")

    for error in errors:
        print(f"FAIL: {error}", file=sys.stderr)
    if not errors:
        print("OK: end-to-end check passed")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

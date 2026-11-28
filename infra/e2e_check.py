"""End-to-end check of a running stack (after `make quickstart`).

Calls the real API like the frontend does and fails unless it returns ranked
Berlin restaurants, some of them carrying the NLP bonus from the review seed
(so the whole chain ran: storage → Spark → PostGIS → seed → API). Also checks
that the Streamlit UI is up. Standard library only.

Usage:
    make e2e-check
    python3 infra/e2e_check.py --api http://localhost:8000 --ui http://localhost:8501
"""

import argparse
import json
import sys
import time
import urllib.request

PAYLOAD = {
    "answers": {
        "q1": "Date night or something romantic",
        "q2": "Dinner",
        "q3": "The atmosphere and vibe",
        "q4": "€€€ Treat yourself",
        "q5": "Something familiar and comforting",
        "q6": "No restrictions",
    },
    "lat": 52.4839,  # HWR Berlin, the frontend's fixed location
    "lng": 13.3434,
    "radius_km": 3,
    "meals": ["Dinner"],
}


def get(url: str, retries: int = 30) -> bytes:
    """GET with retries: the services may still be starting."""
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(url, timeout=10) as response:
                return response.read()
        except OSError:
            if attempt == retries - 1:
                raise
            time.sleep(2)
    raise AssertionError("unreachable")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--ui", default="http://localhost:8501")
    args = parser.parse_args()

    get(f"{args.api}/health")
    request = urllib.request.Request(
        f"{args.api}/recommend",
        data=json.dumps(PAYLOAD).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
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
    if get(f"{args.ui}/_stcore/health").strip() != b"ok":
        errors.append("Streamlit health check failed")

    for error in errors:
        print(f"FAIL: {error}", file=sys.stderr)
    if not errors:
        print("OK: end-to-end check passed")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

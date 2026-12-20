"""Black-box health probe: one request, then a status and latency check.

Exit code 0 means the service answered with 2xx/3xx. Any other result exits 1,
so CI fails instead of hiding the error.
"""
import argparse
import json
import sys
import time
import urllib.request


def check_endpoint(url, timeout=5.0):
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            status = response.status
    except Exception as exc:  # connection refused, timeout, DNS error
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return {
            "ok": False,
            "url": url,
            "status": None,
            "latency_ms": latency_ms,
            "error": str(exc),
        }

    ok = 200 <= status < 400
    return {
        "ok": ok,
        "url": url,
        "status": status,
        "latency_ms": latency_ms,
        "error": None if ok else f"unexpected status {status}",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Probe one HTTP endpoint.")
    parser.add_argument("--url", default="http://localhost:8080")
    parser.add_argument("--timeout", type=float, default=5.0)
    parser.add_argument("--json-out", help="Write the result to this file.")
    args = parser.parse_args(argv)

    result = check_endpoint(args.url, args.timeout)

    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as handle:
            json.dump(result, handle, indent=2)

    if result["ok"]:
        print(
            f"SUCCESS: {args.url} is healthy. "
            f"Response time: {result['latency_ms']} ms (status {result['status']})."
        )
        return 0

    print(f"FAILURE: {args.url} is not healthy. Error: {result['error']}")
    return 1


if __name__ == "__main__":
    sys.exit(main())

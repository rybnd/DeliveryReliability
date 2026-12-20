"""Measure the SLOs in slo-metrics/availability-slo.yaml with a black-box probe.

The app does not export Prometheus metrics yet, so the probe is the measurement
source. It runs N requests, computes availability and p95 latency, compares both
with the targets in the YAML, and exits 1 on a breach (so CI can gate on it).
"""
import argparse
import json
import math
import sys
import time
import urllib.request

DEFAULT_CONFIG = "slo-metrics/availability-slo.yaml"


def load_targets(path):
    """Read objectives from the SLO file. Fall back to the defaults."""
    availability, p95_ms = 0.999, 500.0
    try:
        import yaml

        with open(path, encoding="utf-8") as handle:
            data = yaml.safe_load(handle)
        for indicator in data["spec"]["indicators"]:
            if indicator.get("name") == "availability":
                availability = float(indicator["objective"])
            elif indicator.get("metric") == "p95_ms":
                p95_ms = float(indicator["objective"])
    except (ImportError, FileNotFoundError, KeyError, TypeError) as exc:
        print(f"WARNING: could not read {path} ({exc}). Using defaults.")
    return availability, p95_ms


def probe(url, timeout):
    """Return (good, latency_ms). Good means status below 500, per the SLO."""
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            latency_ms = (time.perf_counter() - start) * 1000
            return response.status < 500, latency_ms
    except Exception:
        return False, None


def percentile(values, pct):
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(pct / 100 * len(ordered)) - 1)
    return ordered[index]


def main(argv=None):
    parser = argparse.ArgumentParser(description="Probe-based SLO report.")
    parser.add_argument("--url", default="http://localhost:8080")
    parser.add_argument("--samples", type=int, default=20)
    parser.add_argument("--interval", type=float, default=0.5, help="Seconds between requests.")
    parser.add_argument("--timeout", type=float, default=5.0)
    parser.add_argument("--config", default=DEFAULT_CONFIG)
    parser.add_argument("--json-out", default="result/slo-report.json")
    args = parser.parse_args(argv)

    availability_target, p95_target = load_targets(args.config)

    good_latencies = []
    good = 0
    for index in range(args.samples):
        ok, latency_ms = probe(args.url, args.timeout)
        if ok:
            good += 1
            good_latencies.append(latency_ms)
        if index < args.samples - 1 and args.interval > 0:
            time.sleep(args.interval)

    availability = good / args.samples if args.samples else 0.0
    p95 = percentile(good_latencies, 95)

    availability_ok = availability >= availability_target
    latency_ok = p95 is not None and p95 <= p95_target
    passed = availability_ok and latency_ok

    report = {
        "url": args.url,
        "samples": args.samples,
        "good": good,
        "bad": args.samples - good,
        "availability": round(availability, 6),
        "availability_target": availability_target,
        "p95_ms": round(p95, 2) if p95 is not None else None,
        "p95_target_ms": p95_target,
        "result": "PASS" if passed else "FAIL",
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

    print(f"SLO report for {args.url}")
    print(f"Samples: {args.samples}  Good: {good}  Bad: {args.samples - good}")
    print(
        f"Availability: {availability * 100:.3f}% "
        f"(target {availability_target * 100:.3f}%) "
        f"{'PASS' if availability_ok else 'FAIL'}"
    )
    p95_text = f"{p95:.1f} ms" if p95 is not None else "no successful request"
    print(f"Latency p95: {p95_text} (target {p95_target:.0f} ms) {'PASS' if latency_ok else 'FAIL'}")
    print(f"Result: {report['result']}")

    if args.json_out:
        try:
            with open(args.json_out, "w", encoding="utf-8") as handle:
                json.dump(report, handle, indent=2)
        except OSError as exc:
            print(f"WARNING: could not write {args.json_out} ({exc}).")

    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())

"""Join chronyc tracking queries to independent PHC reads on the same WSL raw clock."""

import argparse
from bisect import bisect_left
import csv
import json
from pathlib import Path


def direct_samples(directory):
    best = {}
    with (directory / "samples.tsv").open() as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            if int(row["errno"]):
                continue
            begin, end = int(row["raw_before_ns"]), int(row["raw_after_ns"])
            real1, real2 = int(row["real_before_ns"]), int(row["real_after_ns"])
            if end < begin or real2 < real1:
                continue
            epoch = int(row["epoch"])
            candidate = (end - begin, (begin + end) // 2,
                         (real1 + real2) // 2 - int(row["phc_ns"]))
            if epoch not in best or candidate < best[epoch]:
                best[epoch] = candidate
    points = sorted((timestamp, offset) for _, timestamp, offset in best.values())
    if not points:
        raise ValueError("no successful PHC reads")
    return points


def analyze(chrony, direct):
    metadata = json.loads((direct / "metadata.json").read_text())
    points = direct_samples(direct)
    stamps = [stamp for stamp, _ in points]
    with (chrony / "reports.tsv").open() as stream:
        marker = stream.readline().strip()
        if marker != "# boot_id=" + metadata["boot_id"]:
            raise ValueError("chrony and direct PHC records have different boot IDs")
        tracking = [r for r in csv.DictReader(stream, delimiter="\t") if r["report"] == "tracking"]
    if not tracking:
        raise ValueError("no chronyc tracking reports")
    joined = []
    previous_ref = None
    for row in tracking:
        fields = row["chronyc_csv"].split(",")
        begin, end = int(row["raw_before_ns"]), int(row["raw_after_ns"])
        changed = None if previous_ref is None else int(fields[3] != previous_ref)
        previous_ref = fields[3]
        left = bisect_left(stamps, begin) - 1
        right = bisect_left(stamps, end)
        if left < 0 or right == len(stamps):
            continue
        # Keep both measurements. A wall-clock step can invalidate interpolation.
        left_stamp, left_value = points[left]
        right_stamp, right_value = points[right]
        if max(begin - left_stamp, right_stamp - end) > 250_000_000:
            continue
        joined.append((begin, end, fields[3], changed, f"{-float(fields[4]):.9f}",
                       fields[5], fields[11], left_stamp, left_value, right_stamp, right_value))
    if not joined:
        raise ValueError("no valid same-boot overlapping queries within 250 ms of PHC reads")
    with (chrony / "tracking-direct.tsv").open("w", newline="") as out:
        writer = csv.writer(out, delimiter="\t", lineterminator="\n")
        writer.writerow(("query_raw_start_ns", "query_raw_end_ns", "ref_unix_s", "new_ref_since_prior",
                         "system_minus_chrony_s", "last_offset_s", "root_dispersion_s",
                         "left_raw_ns", "left_system_minus_phc_ns", "right_raw_ns", "right_system_minus_phc_ns"))
        writer.writerows(joined)
    print(f"{len(joined)} of {len(tracking)} tracking queries bracketed by direct PHC samples")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("chrony", type=Path)
    parser.add_argument("direct", type=Path)
    args = parser.parse_args()
    analyze(args.chrony, args.direct)

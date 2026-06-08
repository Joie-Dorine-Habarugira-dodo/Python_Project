import argparse
import json
import csv
from datetime import datetime
from collections import defaultdict

def parse_line(line):
    line = line.strip()

    if not line:
        return None

    if line.startswith("{"):
        try:
            data = json.loads(line)

            if all(k in data for k in ("timestamp", "level", "message")):
                return {
                    "timestamp": data["timestamp"],
                    "level":     data["level"].upper(),
                    "message":   data["message"],
                }
        except json.JSONDecodeError:
            pass


    parts = line.split(None, 3)
    if len(parts) >= 4:
        date_str, time_str, level, message = parts[0], parts[1], parts[2], parts[3]
        return {
            "timestamp": f"{date_str} {time_str}",
            "level":     level.upper(),
            "message":   message,
        }

    return None


def passes_filter(entry, level_filter, from_dt, to_dt):
    if level_filter and entry["level"] != level_filter.upper():
        return False

    if from_dt or to_dt:
        entry_dt = None
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
            try:
                entry_dt = datetime.strptime(entry["timestamp"], fmt)
                break
            except ValueError:
                continue

        if entry_dt is None:
            return False

        if from_dt and entry_dt < from_dt:
            return False
        if to_dt and entry_dt > to_dt:
            return False

    return True

def analyze(filepath, level_filter=None, from_dt=None, to_dt=None):
    errors   = 0
    warnings = 0
    info     = 0
    total    = 0

    error_messages = defaultdict(int)

    failure_timestamps = []

    filtered_entries = []

    print(f"\nReading file: {filepath}\n")

    with open(filepath, encoding="utf-8", errors="replace") as f:
        for line_number, raw_line in enumerate(f, start=1):

            entry = parse_line(raw_line)
            if entry is None:
                print(f"  [skipped] Line {line_number}: {raw_line.strip()}")
                continue

            if not passes_filter(entry, level_filter, from_dt, to_dt):
                continue

            total += 1
            level = entry["level"]

            if level == "ERROR":
                errors += 1
                error_messages[entry["message"]] += 1
                failure_timestamps.append(entry["timestamp"].split(" ")[-1])

            elif level in ("WARNING", "WARN"):
                warnings += 1

            elif level == "INFO":
                info += 1

            filtered_entries.append(entry)

    most_common_error = (
        max(error_messages, key=error_messages.get)
        if error_messages
        else "N/A"
    )

    return {
        "total":               total,
        "errors":              errors,
        "warnings":            warnings,
        "info":                info,
        "most_common_error":   most_common_error,
        "failure_timestamps":  failure_timestamps,
        "filtered_entries":    filtered_entries,
    }



def export_csv(stats, output_path):
    rows = [
        ("metric",            "value"),
        ("total_logs",        stats["total"]),
        ("errors",            stats["errors"]),
        ("warnings",          stats["warnings"]),
        ("info",              stats["info"]),
        ("most_common_error", stats["most_common_error"]),
    ]

    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerows(rows)

    print(f"\n✓ Summary exported to: {output_path}")


def main():
    parser = argparse.ArgumentParser(
        description="Analyze a log file and print a clean summary."
    )

    parser.add_argument(
        "-file",
        required=True,
        help='Path to the log file, e.g. -file app.log'
    )

    parser.add_argument(
        "--level",
        help='Show only this level, e.g. --level ERROR',
        default=None
    )

    parser.add_argument(
        "--from",
        dest="from_time",
        help='Start of time range, e.g. --from "2024-01-15 10:00"',
        default=None
    )

    parser.add_argument(
        "--to",
        dest="to_time",
        help='End of time range, e.g. --to "2024-01-15 12:00"',
        default=None
    )

    parser.add_argument(
        "-export",
        help='Save summary to a CSV file, e.g. -export summary.csv',
        default=None
    )

    args = parser.parse_args()
    time_format = "%Y-%m-%d %H:%M"
    from_dt = None
    to_dt   = None

    if args.from_time:
        try:
            from_dt = datetime.strptime(args.from_time, time_format)
        except ValueError:
            print(f"Error: --from value '{args.from_time}' must be in format 'YYYY-MM-DD HH:MM'")
            return

    if args.to_time:
        try:
            to_dt = datetime.strptime(args.to_time, time_format)
        except ValueError:
            print(f"Error: --to value '{args.to_time}' must be in format 'YYYY-MM-DD HH:MM'")
            return

    try:
        stats = analyze(
            filepath=args.file,
            level_filter=args.level,
            from_dt=from_dt,
            to_dt=to_dt,
        )
    except FileNotFoundError:
        print(f"Error: File not found → {args.file}")
        return

    timestamps_preview = ", ".join(stats["failure_timestamps"][:10])
    if len(stats["failure_timestamps"]) > 10:
        timestamps_preview += " ..."

    print("\n" + "=" * 45)
    print(f"{'Total logs:':<22} {stats['total']:>10}")
    print(f"{'Errors:':<22} {stats['errors']:>10}")
    print(f"{'Warnings:':<22} {stats['warnings']:>10}")
    print(f"{'Info:':<22} {stats['info']:>10}")
    print(f"{'Most frequent error:':<22} \"{stats['most_common_error']}\"")
    if timestamps_preview:
        print(f"Failure timestamps:   {timestamps_preview}")
    print("=" * 45)

    if args.export:
        export_csv(stats, args.export)


if __name__ == "__main__":
    main()
import argparse
import csv
from datetime import date, datetime


def load_items(filename):
    items = []
    with open(filename, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            due_text = row["due_date"].strip()
            if due_text:
                due = datetime.strptime(due_text, "%Y-%m-%d").date()
                items.append({
                    "item": row["item"].strip(),
                    "owner": row["owner"].strip(),
                    "due": due,
                })
    return items


def classify(items, today, warning_days):
    """Add days_left and status to each item, sorted by urgency."""
    for entry in items:
        days_left = (entry["due"] - today).days
        entry["days_left"] = days_left
        if days_left < 0:
            entry["status"] = "OVERDUE"
        elif days_left <= warning_days:
            entry["status"] = "DUE SOON"
        else:
            entry["status"] = "OK"

    items.sort(key=lambda entry: entry["days_left"])
    return items


def write_report(items, output_path):
    """Write the status report to a CSV. Returns how many rows were written."""
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["status", "days_left", "due_date", "item", "owner"])
        for entry in items:
            writer.writerow([
                entry["status"],
                entry["days_left"],
                entry["due"],
                entry["item"],
                entry["owner"],
            ])
    return len(items)


def main():
    parser = argparse.ArgumentParser(
        description="Flag access review items that are overdue or due soon."
    )
    parser.add_argument("--input", required=True,
                        help="Path to the access reviews CSV")
    parser.add_argument("--output", required=True,
                        help="Path to write the status report CSV")
    parser.add_argument("--warning-days", type=int, default=45,
                        help="Days before the due date to flag an item as DUE SOON")
    args = parser.parse_args()

    items = load_items(args.input)
    items = classify(items, date.today(), args.warning_days)

    for entry in items:
        print(entry["status"], "|", entry["days_left"], "days |", entry["item"])

    try:
        count = write_report(items, args.output)
        print()
        print("Saved report with", count, "rows to", args.output)
    except PermissionError:
        print()
        print("Could not save —", args.output, "may be open in Excel. Close it and run again.")


if __name__ == "__main__":
    main()
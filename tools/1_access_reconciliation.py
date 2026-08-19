import argparse
import csv

parser = argparse.ArgumentParser(
    description="Reconcile system access against the HR roster."
)
parser.add_argument("--system-access", required=True,
                    help="Path to the system access export CSV")
parser.add_argument("--hr-roster", required=True,
                    help="Path to the HR roster CSV")
parser.add_argument("--output", required=True,
                    help="Path to write the exceptions CSV")
args = parser.parse_args()


def load_usernames(filename):
    usernames = set()
    with open(filename, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            username = row["username"].strip()
            if username:
                usernames.add(username)
    return usernames


system_accounts = load_usernames(args.system_access)
hr_employees = load_usernames(args.hr_roster)

exceptions = system_accounts - hr_employees

print("Accounts with access:", len(system_accounts))
print("Active employees:", len(hr_employees))
print("Accounts to Investigate:", len(exceptions))
print()

for account in sorted(exceptions):
    print(" -", account)

try:
    with open(args.output, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["username"])
        for account in sorted(exceptions):
            writer.writerow([account])

    print()
    print("Saved", len(exceptions), "exceptions to", args.output)
except PermissionError:
    print()
    print("Could not save the file - it may be open in Excel.")
    print("Please close the file and try again.")
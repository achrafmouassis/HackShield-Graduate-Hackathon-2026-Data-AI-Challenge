"""Live English evidence browser for the standard VeriClaim decision command."""

import argparse
from decimal import Decimal
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import mkdtemp


ROOT = Path(__file__).resolve().parent
CLI = ROOT / "vericlaim.py"
DEFAULT_DATASET = ROOT / "data/synthetic-dataset"
HELP = ("Type a case number, folder PATH, refresh, payment, why, evidence N, open N, "
        "photo REFERENCE, images N, help, or quit.")


def execute(arguments):
    process = subprocess.run(arguments, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=180)
    if process.returncode:
        raise ValueError(process.stderr.strip() or "The decision command failed.")
    return json.loads(process.stdout)


def money(value):
    return f"{Decimal(value['amount']):,.2f} {value['currency']}" if value else "Unavailable"


def human_location(location):
    if "json_pointer" in location:
        return f"JSON Pointer {location['json_pointer'] or '/'}"
    if "page" in location:
        return f"page {location['page']}, line {location['line']}"
    if "start_line" in location:
        return f"lines {location['start_line']}–{location['end_line']}"
    return "Location unavailable"


def open_local(path):
    if not path.is_file():
        raise ValueError(f"Source is unavailable: {path}")
    if os.name == "nt":
        os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


class Demo:
    def __init__(self, args):
        self.args = args
        self.selection = None
        self.data = None
        self.facts = []
        self.indices = {}
        self.photo_output = None
        self.photos = []
        source = json.loads((DEFAULT_DATASET / "claims.json").read_text(encoding="utf-8"))
        self.cases = [case["claim_id"] for case in source]

    def case_command(self):
        flag, selected = self.selection
        args = [sys.executable, str(CLI), flag, str(selected), "--decide"]
        if flag == "--folder" and self.args.dataset:
            args.extend(("--dataset", str(self.args.dataset)))
        return args

    def refresh(self):
        if not self.selection:
            raise ValueError("Choose a claim first.")
        self.data = None
        self.facts = []
        self.indices = {}
        self.photos = []
        self.data = execute(self.case_command())
        self.facts = self.data["evidence_store"]["evidences"]
        self.indices = {fact["evidence_id"]: index for index, fact in enumerate(self.facts, 1)}
        self.summary()

    def numbers(self, identifiers):
        return ", ".join(f"evidence {self.indices[identifier]}" for identifier in identifiers)

    def summary(self):
        data = self.data
        print(f"\nCase {data['claim_id']}")
        print(f"Coverage {data['coverage_decision']} | Route {data['route']} | Fraud risk "
              f"{data['fraud_risk']} | Score {data['fraud_score']:.2f}")
        print(data["explanation"])
        if data["payment"]:
            print("Type payment to follow the payment to the repair estimate, deductible, and clauses.")
        for item in data["estimate_checks"]:
            print(f"Estimate {Path(item['source_ref']).name}")
            print(f"  Incident date {item['incident_date']} | Estimate date {item['estimate_date'] or 'Unavailable'}")
            amounts = ", ".join(money(amount) for amount in item["declared_amounts"])
            print(f"  Declared {amounts or 'Unavailable'} | Estimate {money(item['estimate_total'])}")
            if item["amount_comparison_reasons"]:
                print("  Amount comparison: " + " ".join(item["amount_comparison_reasons"]))
        for signal in data["fraud_signals"]:
            print(f"Signal {signal['rule']} (+{signal['contribution']:.2f})")
            print(f"  {signal['explanation']} [{self.numbers(signal['evidence_ids'])}]")
            print(f"  Handler action: {signal['verification_requested']}")
        for request in data["review_requests"]:
            print(f"Review request: {request['reason']} [{self.numbers(request['evidence_ids'])}]")
        if data["clauses"]:
            print("Applied clauses: " + ", ".join(item["clause_id"] for item in data["clauses"]))
        print(f"{len(self.facts)} evidence records. Type why or evidence N to inspect them.")

    def why(self):
        for clause in self.data["clauses"]:
            print(f"\n{clause['clause_id']} ({clause['status']})")
            print(f"{clause['passage']} [{self.numbers([clause['clause_evidence_id']])}]")
            for item in clause["conditions"]:
                print(f"  {item['reason']} [{self.numbers(item['evidence_ids'])}]")
        print("\nEvidence index")
        for index, fact in enumerate(self.facts, 1):
            print(f"  {index}. {fact['claim']} — {Path(fact['source_ref']).name}, "
                  f"{human_location(fact['attributes']['location'])}")

    def payment(self):
        payment = self.data["payment"]
        if payment is None:
            print("No payment was determined.")
            return
        currency = payment["currency"]
        final, base, deductible = (money({"amount": payment[key], "currency": currency})
                                   for key in ("payment", "eligible_base", "deductible"))
        print(f"Payment {final} = eligible repair base {base} − deductible {deductible}.")
        for field in ("estimate_total_ttc", "policy_candidate"):
            for clause in self.data["clauses"]:
                if clause["clause_id"] != "C-05":
                    continue
                for condition in clause["conditions"]:
                    for identifier in condition["evidence_ids"]:
                        fact = self.facts[self.indices[identifier] - 1]
                        if fact["attributes"]["field"] == field:
                            self.show_evidence(self.indices[identifier])
        self.why()

    def show_evidence(self, number, launch=False):
        if not 1 <= number <= len(self.facts):
            raise ValueError("That evidence number is out of range.")
        fact = self.facts[number - 1]
        attributes = fact["attributes"]
        path = Path(fact["source_ref"])
        print(f"\nEvidence {number} — {fact['claim']}")
        print(f"{path} | {human_location(attributes['location'])}")
        print("Original passage:")
        print(attributes["original_passage"])
        print("Normalized value: " + json.dumps(attributes["value"], ensure_ascii=True))
        if launch:
            open_local(path)

    def photo(self, reference):
        if self.selection[0] != "--folder" or not self.args.vision_python or not self.args.weights:
            raise ValueError("Photo inspection requires an external folder plus --vision-python and --weights.")
        result_path = Path(mkdtemp(prefix="vericlaim-photo-demo-")).resolve() / "result"
        command = [str(self.args.vision_python), str(ROOT / "experiments/run_photo_experiment.py"),
                   "inspect", str(self.args.weights), str(result_path), "--folder", str(self.selection[1]),
                   "--photo", reference, "--document-python", sys.executable, "--device", self.args.vision_device]
        if self.args.dataset:
            command.extend(("--dataset", str(self.args.dataset)))
        result = execute(command)
        visual = result.pop("visual_assessment")
        self.data = result
        self.facts = result["evidence_store"]["evidences"]
        self.indices = {fact["evidence_id"]: index for index, fact in enumerate(self.facts, 1)}
        self.photo_output = result_path
        self.photos = visual["photos"]
        for index, entry in enumerate(self.photos, 1):
            print(f"Photo {index} {entry['reference']} — {entry['status']}")
            if entry.get("reason"):
                print(entry["reason"])
            for observation in entry["observations"]:
                print(f"  {observation['class']} | Visual confidence {observation['visual_confidence']:.3f} "
                      f"| Region {observation['bbox_xyxy']}")
            print(f"  Original: {entry['source_ref']}")
            if entry.get("overlay"):
                print(f"  Overlay: {self.photo_output / entry['overlay']}")
        print("Use images N to open the original and the overlay. The fraud score remains a separate result.")

    def images(self, index):
        if not 1 <= index <= len(self.photos):
            raise ValueError("That photo number is out of range.")
        photo = self.photos[index - 1]
        open_local(Path(photo["source_ref"]))
        if photo.get("overlay"):
            open_local(self.photo_output / photo["overlay"])

    def menu(self):
        print("\nVeriClaim — local evidence demo")
        for index, case in enumerate(self.cases, 1):
            print(f"  {index}. {case}")
        print(HELP)

    def handle(self, raw):
        action, _, value = raw.strip().partition(" ")
        argument = value.strip()
        if action == "quit":
            return False
        if action == "folder":
            self.selection = ("--folder", Path(argument.strip('"')).expanduser().resolve())
            self.refresh()
        elif action.isdigit() and 1 <= int(action) <= len(self.cases):
            self.selection = ("--claim-id", self.cases[int(action)-1])
            self.refresh()
        elif action == "refresh":
            self.refresh()
        elif action in {"", "help"}:
            self.menu()
        elif not self.data:
            raise ValueError("Choose a valid claim first.")
        elif action == "why":
            self.why()
        elif action == "payment":
            self.payment()
        elif action in {"evidence", "open", "images"}:
            if not argument.isdigit():
                raise ValueError(f"Type {action} followed by its index number.")
            if action == "images":
                self.images(int(argument))
            else:
                self.show_evidence(int(argument), launch=action == "open")
        elif action == "photo":
            self.photo(argument.strip('"'))
        else:
            raise ValueError("Unknown command. Type help to see the available commands.")
        return True


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    start = parser.add_mutually_exclusive_group()
    start.add_argument("--claim-id")
    start.add_argument("--folder", type=Path)
    parser.add_argument("--dataset", type=Path, help="Policy catalog for external dossiers.")
    parser.add_argument("--vision-python", type=Path)
    parser.add_argument("--weights", type=Path)
    parser.add_argument("--vision-device", default="0")
    args = parser.parse_args()
    for key in ("folder", "dataset", "vision_python", "weights"):
        path = getattr(args, key)
        if path:
            setattr(args, key, path.resolve())
    demo = Demo(args)
    demo.menu()
    if args.folder or args.claim_id:
        if args.folder:
            demo.selection = ("--folder", args.folder)
        else:
            demo.selection = ("--claim-id", args.claim_id)
        try:
            demo.refresh()
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print(f"Error: {error}")
    while True:
        try:
            print("\nReady for a command.", flush=True)
            if not demo.handle(input("vericlaim> ")):
                break
        except (EOFError, KeyboardInterrupt):
            break
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print(f"Error: {error}")


if __name__ == "__main__":
    main()

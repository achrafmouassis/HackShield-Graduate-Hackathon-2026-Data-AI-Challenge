"""Save actual demo transcripts, including a document changed during a live session."""

import argparse
import json
import os
from pathlib import Path
from queue import Empty, Queue
import shutil
import subprocess
import sys
from threading import Thread

from evaluation.prepare import ROOT, merge, read, render_quote, verify_freeze, write


DEMO = ROOT / "demo.py"


def capture(path, inputs, *args):
    execution = subprocess.run([sys.executable, str(DEMO), *args], input=inputs, cwd=ROOT,
                               capture_output=True, encoding="utf-8", timeout=180, check=True,
                               env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    path.write_text(execution.stdout, encoding="utf-8")
    return execution.stdout


def live_change(output, working, plan):
    folder = working / "changed-while-open"
    shutil.copytree(output / "inputs" / "baseline", folder)
    quote = folder / "estimate-a.pdf"
    shutil.copyfile(quote, working / "estimate-before.pdf")
    environment = dict(os.environ, PYTHONIOENCODING="utf-8")
    argv = [sys.executable, "-u", str(DEMO), "--folder", str(folder),
            "--dataset", str(output / "inputs" / "dataset")]
    process = subprocess.Popen(argv, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True, encoding="utf-8", env=environment)
    lines = []
    events = Queue()

    def read_output():
        for line in process.stdout:
            lines.append(line)
            if "Ready for a command." in line:
                events.put("ready")

    reader = Thread(target=read_output)
    reader.start()
    try:
        events.get(timeout=45)
        initial = "".join(lines)
        if "Coverage covered | Route automatic" not in initial:
            raise ValueError("The live demo did not begin with the expected payment decision.")
        modified = merge(plan["quote"], {"date": "2026-10-03"})
        render_quote(quote, modified)
        process.stdin.write("refresh\nwhy\nquit\n")
        process.stdin.flush()
        if process.wait(timeout=90):
            raise ValueError("The live demo returned an error.")
    except Empty as error:
        raise ValueError("The interactive demo did not become ready.") from error
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)
        process.stdin.close()
        reader.join(timeout=10)
        process.stdout.close()
    transcript = "".join(lines)
    if (transcript.count(f"Case {plan['declaration']['claim_id']}") != 2
            or "Coverage undetermined | Route fraud_review" not in transcript
            or "Estimate date 2026-10-03" not in transcript
            or "earlier repairs" not in transcript):
        raise ValueError("The refreshed demo did not surface the changed estimate and review action.")
    (working / "modified-piece.txt").write_text(transcript, encoding="utf-8")
    return {"claim_id": plan["declaration"]["claim_id"], "changed": "Estimate date 2026-10-15 → 2026-10-03",
            "before": ["covered", "automatic"], "after": ["undetermined", "fraud_review"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("--transcripts", type=Path, help="Write to a fresh transcript directory.")
    parser.add_argument("--vision-python", type=Path)
    parser.add_argument("--weights", type=Path)
    parser.add_argument("--photo-folder", type=Path)
    parser.add_argument("--photo-reference", default="usable.jpg")
    args = parser.parse_args()
    output = args.results.resolve()
    verify_freeze(output)
    plan = read(output / "frozen-plan.json")
    working = args.transcripts.resolve() if args.transcripts else output / "demo"
    working.mkdir(parents=True)
    first = capture(working / "official-001.txt", "1\npayment\nquit\n")
    assert all(word in first for word in ("Payment 1,550.00 EUR", "1,850.00 EUR", "300.00 EUR",
                                         "C-01", "C-05", "Montant total TTC: 1850 EUR"))
    second = capture(working / "official-002.txt", "2\nwhy\nquit\n")
    assert "Provide a dated, itemized repair estimate" in second
    third = capture(working / "official-003.txt", "3\nwhy\nquit\n")
    assert all(word in third for word in ("9,800.00 EUR", "1,850.00 EUR", "2026-11-18", "2026-11-25",
                                         "Handler action", "earlier repairs"))
    result = {"official_transcripts": 3, "live_change": live_change(output, working, plan)}
    vision_options = (args.vision_python, args.weights, args.photo_folder)
    if all(vision_options):
        transcript = capture(working / "photo-optional.txt", f"photo {args.photo_reference}\nquit\n",
                             "--folder", str(args.photo_folder.resolve()),
                             "--vision-python", str(args.vision_python.resolve()),
                             "--weights", str(args.weights.resolve()))
        overlay = next((Path(line.split("Overlay: ", 1)[1]) for line in transcript.splitlines()
                        if "Overlay: " in line), None)
        if not overlay or not overlay.is_file() or "Visual confidence" not in transcript:
            raise ValueError("The optional demo did not generate an inspectable overlay.")
        result["photo"] = {"status": "observed", "overlay": str(overlay)}
    write(working / "verification.json", result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

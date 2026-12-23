"""Wait for RGB extraction and per-view recovery, run the train-only auxiliary task once."""
from pathlib import Path
import json, time, sys, subprocess, msvcrt

root = Path(__file__).resolve().parent
cache = root / "paired_rgb"


def main():
    done = cache / "attention.done"
    if done.exists():
        print(done.read_text())
        return
    while not all((cache/("recovered-"+view+".json")).exists() for view in ("front","side")):
        time.sleep(60)
    with subprocess.Popen([sys.executable,"-B","attention_run.py","--rgb","--complete"],
                          cwd=root, stdout=subprocess.PIPE, text=True) as proc:
        run = None
        for line in proc.stdout:
            print(line.strip(),flush=True)
            if line.startswith(str(root / "runs")):
                run = Path(line.strip())
        if proc.wait() or run is None:
            raise RuntimeError("Full RGB training failed")
    checkpoint = run/"best.pt"
    report = json.loads((run/"epochs.json").read_text())
    config = json.loads((run/"config.json").read_text())
    if not config["complete"] or len(report)!=config["epochs"]:
        raise ValueError("Incomplete train run")
    subprocess.run([sys.executable,"-B","generate_local.py","--checkpoint",str(checkpoint),
                    "--evaluate","--text","Today we are going to make a cup of tea."],cwd=root,check=True)
    done.write_text(run.name)


if __name__ == "__main__":
    with (cache/"attention.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        main()

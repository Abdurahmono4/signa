"""Wait for RGB extraction and per-view recovery, run the train-only auxiliary task once."""
from pathlib import Path
import json, time, sys, subprocess, msvcrt, hashlib

root = Path(__file__).resolve().parent
cache = root / "paired_rgb"


def main():
    done = cache / "attention.done"
    if done.exists():
        print(done.read_text())
        return
    summary=cache/'complete_views_v2/summary.json'
    while not (summary.is_file() and (cache/'complete.done').is_file() and
               hashlib.sha256(summary.read_bytes()).hexdigest()==(cache/'complete.done').read_text()):
        time.sleep(30)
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
    for script in ("verify_training.py","compare_attention.py"):
        subprocess.run([sys.executable,"-B",script,"--run",str(run)],cwd=root,check=True)
    tmp=done.with_suffix(".tmp")
    tmp.write_text(run.name)
    tmp.replace(done)


if __name__ == "__main__":
    with (cache/"attention.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        main()

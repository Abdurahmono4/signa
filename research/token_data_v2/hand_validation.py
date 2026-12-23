"""Decoder-only paired validation. Frozen reference tokens, no text generation."""
import json
import torch
from local_decoder import Decoder, OUT, load


@torch.inference_mode()
def measure(path):
    state = torch.load(path, map_location="cpu", weights_only=True)
    decoder = Decoder()
    decoder.load_state_dict(state["state"])
    decoder.eval()
    sums = {}
    for x, target, _, teacher in load("val", 32):
        if teacher != state["teacher"]:
            raise ValueError("Inconsistent teacher provenance")
        pose = decoder(x[None])[0] * state["scale"] + state["mean"]
        if pose.shape != target.shape or not torch.isfinite(pose).all():
            raise ValueError("Invalid pose")
        for side, start in (("left", 30), ("right", 75)):
            err = (pose - target)[:, start:start+45].double()
            for order, metric in enumerate(("angle", "delta", "delta2")):
                diff = err.diff(n=order, dim=0)
                item = sums.setdefault(side+"_"+metric, [0., 0])
                item[0] += diff.square().sum().item()
                item[1] += diff.numel()
    return {k:(value/n)**.5 for k,(value,n) in sums.items()}


if __name__ == "__main__":
    torch.set_num_threads(2)
    result = {"validation":32, "pilot":measure(OUT/"decoder.pt")}
    full = OUT/"full/decoder.pt"
    if full.exists():
        result["full"] = measure(full)
        result["improved"] = all(result["full"][k] < v for k,v in result["pilot"].items())
    print(json.dumps(result, indent=2))
    (OUT/"hands.json").write_text(json.dumps(result, indent=2))

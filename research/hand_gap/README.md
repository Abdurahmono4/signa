# How2Sign hand gap pilot

Offline experiment for reconstructing missing **2D** fingertip positions. No production weights or avatar changes are loaded from this folder.

## Reproduce

Python 3.11, NumPy 1.26.4 and PyTorch 2.5 CPU for training and evaluation. The extraction run used NumPy 2.4.6. Run in this folder with the relevant Python environment active.

    python prepare.py
    python train.py
    python evaluate.py runs/<timestamp>

Use local How2Sign train and validation OpenPose .tar.gz files under datasets/how2sign. The frozen research/token_data_v2/manifest.json must contain splits.train and splits.val arrays of id (SENTENCE_NAME), source (VIDEO_ID) and text. Its SHA256 must match manifest_sha256 in checks.json. Do not substitute the test split. Local labels, windows, checkpoints and source videos are excluded. Extraction replaces local arrays. Training creates a new run directory.

The pilot reads the first 2000 eligible training clips in archive order. The local training gzip failed an earlier full-stream integrity check beyond the portion used here. Replicate with an intact archive before publication. Each hand is assessed separately. Keep at most six nonoverlapping windows of 12 consecutive frames per hand, requiring all 21 points above 0.2 confidence and visible shoulders. Normalize by shoulder width in the first visible frame. The filters select easier tracks. Signer independence is unknown.

The network predicts residuals on top of linear interpolation. The input contains interpolated positions, first differences and a gap indicator. It uses future observations and is unsuitable for zero-latency streaming. Compare 2, 4 and 8 hidden frames, with equal weight over gap lengths. Score Euclidean fingertip distance as percent of shoulder width. The three checkpoints are selected on the same validation set as the reported scores. The bootstrap resamples source-level paired differences with equal weight per source. Its interval excludes neither a small regression nor a gain. These are exploratory measurements against OpenPose estimates, not ASL comprehension scores.

# Magpie NN training on the Windows laptop

Machine: Ryzen 9 7745HX, RTX 4070 Laptop GPU (8 GB), Windows 10 or 11, about 2 GB free disk.

You train the small sharpness network (about 85,000 weights) on the RTX 4070, then bring four files back to the
Linux machine for scoring. Nothing here needs the Magpie repository, the RAW files or your ratings.

- Kit: `nn-train-kit.tar`. It holds `train.py`, `README.md`, this file and the `bundle` folder (242 sharp source
  crops plus 130 bursts with machine blur labels; no human ratings).
- Time: about 15 minutes of setup. The full run is 20,000 steps. On the Linux machine's CPU it would take roughly
  30 minutes; the GPU should be faster, but it has not been measured on the 4070. Please note the wall time.


## 1. One-time setup

Use Command Prompt (cmd), not PowerShell, so the activate script runs without policy changes.

1. Driver: run `nvidia-smi`. It must list the RTX 4070 Laptop GPU and a driver of 570 or newer. If not, update
   it from the NVIDIA app.
2. Python: install 3.12 or 3.13 (64-bit) from python.org with "Add python.exe to PATH" ticked. Check with
   `py -3.12 --version`. Avoid 3.14: PyTorch's Windows CUDA wheels may not exist for it yet.
3. Folder and environment:

       mkdir C:\magpie-nn
       cd C:\magpie-nn
       py -3.12 -m venv nn-venv
       nn-venv\Scripts\activate.bat
       python -m pip install --upgrade pip

4. PyTorch with CUDA. A plain `pip install torch` gives the CPU-only build on Windows. Take the CUDA command from
   the selector at https://pytorch.org/get-started/locally/ (Stable, Windows, Pip, Python, the newest CUDA listed).
   It looks like this:

       pip install torch --index-url https://download.pytorch.org/whl/cu128
       pip install numpy onnx

5. Check that the GPU is seen:

       python -c "import torch; print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0))"

   Expect a version ending in `+cu128` (or similar), `True`, and `NVIDIA GeForce RTX 4070 Laptop GPU`.


## 2. Unpack and smoke test

Copy `nn-train-kit.tar` to `C:\magpie-nn`, then:

    cd C:\magpie-nn
    certutil -hashfile nn-train-kit.tar SHA256
    tar -xf nn-train-kit.tar
    dir
    python train.py --smoke --bundle bundle --out smoke --device cuda

- Compare the hash with the one Claude gave you in chat; if it differs, copy the file again.
- After unpacking, `dir` shows `bundle`, `train.py`, `README.md` and this file.
- The smoke test runs 30 steps and ends with `smoke\model.onnx` written, in about a minute. It proves that the GPU,
  the bundle and the ONNX export all work. Delete the `smoke` folder afterwards.


## 3. Full training run

Run the defaults first, so the result is comparable with the design. A bigger batch is a later, separate run.

    cd C:\magpie-nn
    nn-venv\Scripts\activate.bat
    python train.py --bundle bundle --out run1 --device cuda --threads 8

- What it does: 20,000 steps of 64 tiles, validation and a checkpoint every 500 steps, the machine-label loss at
  weight 0.3. At the end it reloads the best checkpoint and writes `run1\model.onnx`.
- Progress: `run1\log.csv` grows every 500 steps; the validation loss should fall over the first few thousand steps.
- Stop and resume: Ctrl+C stops it. Running the same command again resumes from `run1\ckpt.pt`; at most 500 steps
  are lost.
- Laptop settings: keep it on the charger, choose the Best performance power mode, and stop sleep on AC with
  `powercfg /change standby-timeout-ac 0` (set it back afterwards, e.g. `powercfg /change standby-timeout-ac 30`).
  Close games and browsers that use the GPU.
- Do not change `--steps`, `--batch`, `--lr` or `--aux-weight` for run 1. If run 1 is promising, run 2 can try
  `--batch 256` into a new `--out` folder.


## 4. Bring the results back

Copy these four files from `C:\magpie-nn\run1` to the Linux machine, into `magpie-data/_scratch/nn-design/run1/`,
then tell Claude. Claude runs the scoring and gives the go / kill verdict.

- `model.onnx` (what the scoring reads)
- `summary.json` and `log.csv` (the training record)
- `best.pt` (the weights, for a later fine-tune)

The bars to clear: pair accuracy of 0.854 or more on the Pair Rating picks (the fine-detail baseline; merged11 is
0.76), and no loss against merged11 on the 854-frame graded set (0.93 AUC).


## 5. Troubleshooting

- `torch.cuda.is_available()` prints `False`: the CPU build got installed. Run `pip uninstall -y torch`, then
  repeat step 4 with the `--index-url` line.
- `python` opens the Microsoft Store: Settings > Apps > Advanced app settings > App execution aliases, turn off the
  two python entries, or use `py -3.12`.
- `No matching distribution found for torch`: the Python version is too new for the CUDA wheels; make the venv
  with 3.12.
- `CUDA out of memory`: lower `--batch` (try 32). Unlikely at 64 with 8 GB.
- ONNX export error at the very end: `pip install onnx`, then rerun the same command; it resumes and only exports.
- Training is slow or the GPU sits idle: check that the log names `cuda`; plug in the charger; in the NVIDIA Control
  Panel set python.exe to the high-performance NVIDIA processor.
- `activate` is not recognised in PowerShell: use cmd, or run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`
  once.

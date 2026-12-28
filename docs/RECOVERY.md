# PoultrySense recovery

Save this page outside your laptop and chat account. A new chat can read these instructions. It cannot recover missing private files.

## Before a loss

**Phone training recovery** · Save the base `PoultrySense-T4.zip`, `runs/model7/PoultrySense-Focused.ipynb`, the entire `runs/phone/` folder, `videos/train/` including review JSON, and `dataset/sources/shed/` including the import index and labels. Keep the exact notebook and ZIP used for each result. A clone alone cannot reproduce this private experiment.

Unsynced photos are in the server database. [Sync them](../GUIDE.md#private-training-samples) before making a backup if you want them on disk. Sync removes verified downloads from the server. Do not sync again just to test a restore. Check the existing pair with `.\.edge\Scripts\python -B vision/check_phone_bundle.py`. Use `.\.edge\Scripts\python -B tests/phone_pipeline.py` on the restored owner workspace for a temporary offline check.

1. Keep access to GitHub, Render, MongoDB Atlas and Google independent of this chat. Keep account recovery codes offline. The private [GitHub repository](https://github.com/alanjoyes7/PoultrySense) contains committed code only. Push reviewed source changes separately. Never add credentials, private recordings or farm records to Git.
2. Stop training, imports and local app writes. Use your own encrypted external disk with at least 16 GB free for the current snapshot. Replace E with its actual drive letter and choose a fresh folder each time. From PowerShell in D:\Mini Project run

```powershell
.\.edge\Scripts\python -m vision.backup_project "E:\PoultrySense-01"
.\.edge\Scripts\python -m vision.backup_project "E:\PoultrySense-01" --verify
```

Wait for verification. Retain the previous copy until a restore works. Repeat after new recordings, labeling or training. Keep a second protected copy elsewhere.

**Included** — working source including uncommitted files, models, datasets, videos, runs, notebook, T4 ZIP and three model selection files when present. Treat the entire snapshot as private. File hashes check accidental damage.

**Save separately under your control** — .env, firmware/src/farm_config.h, local data/ while stopped, any needed .local/ materials such as grant documents, and a separate authorized Atlas database backup. The script skips these except selected model metadata. It also skips Git history, installed environments, caches, logs and common key/database extensions. Check vision/backup_project.py for exclusions. Save any unpushed Git history separately if needed. A T4 ZIP alone lacks raw recordings and the full application.

## Restore on a trusted Windows computer

Install Python 3.12, Git and Chrome. Use your own protected Windows profile. Avoid placing private footage or credentials on a borrowed machine. If working with a friend, provide only the files they are allowed to handle.

1. Verify your trusted copy before restoring. Use the backup folder as the working directory for this command only.

```powershell
Set-Location "E:\PoultrySense-01"
py -3.12 -m vision.backup_project "E:\PoultrySense-01" --verify
```

2. Copy the verified folder into an empty D:\Mini Project. Keep the backup intact. For Git history clone the repository separately and compare differences before merging. If you have only GitHub, use the command below in place of the copy. Local-only work will be missing.

```powershell
git clone https://github.com/alanjoyes7/PoultrySense.git "D:\Mini Project"
```

3. From the restored folder, run locally with no production environment variables or production .env. First launch generates fresh ADMIN_TOKEN and DEVICE_TOKEN. Keep MONGODB_URI and MODEL_SITE unset. Restore real records separately only on your own trusted machine.

```powershell
Set-Location "D:\Mini Project"
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
py -3.12 -m venv .edge
.\.edge\Scripts\python -m pip install -r vision/requirements.txt onnx==1.19.1
.\.venv\Scripts\python -m pytest -q
.\.edge\Scripts\python vision/update_model.py --list
.\.edge\Scripts\python vision/update_dataset.py --dry-run
.\.venv\Scripts\python start.py
```

Open http://127.0.0.1:8000/dashboard. For local camera controls stop with Ctrl+C and use `.\.edge\Scripts\python start.py --camera --weights models/model1.pt`. Only load trusted weights. If the drive changes, inspect generated split lists and YAML under dataset/sources for old absolute paths before training. Change only the working copy. See [the field guide](../GUIDE.md) for training.

## Copy into a fresh Codex chat

> Help restore PoultrySense on Windows using free tools. Work locally in D:\Mini Project. Read docs/RECOVERY.md, GUIDE.md and README.md if present. First inventory the files. Verify my trusted PoultrySense-backup.json snapshot and restore into a new folder. If unavailable, clone the private alanjoyes7/PoultrySense repository with authorized access and identify missing work. Preserve local changes. Rebuild the Python 3.12 environments, check dependencies, run tests, list models, dry-run dataset checks and start the dashboard locally with fresh local credentials. Verify models/model1.pt and models/model1.onnx, videos, dataset, PoultrySense-T4.zip and PoultrySense_Colab.ipynb. Never print secrets or ask for passwords in chat. Guide me through any required sign-ins. Do not deploy, push, delete, reset, train, change production data or promote models without explicit approval.
>
> The aim is early warning from movement, feeding and laying changes. Hens and quails share the bird class. Eggs are separate. The last verified browser baseline was Balanced + Model5. Check which weights are active on the restored machine and hosted camera separately. Retain reference.pt and reference.onnx for the original model4, plus packaged.onnx for the trustworthy export graph. Keep runs/history/legacy and runs/model1/import.json with the model files to preserve the numbering and prevent duplicate imports. Read docs/AGENT_HANDOFF.md for the latest status. Check the actual active version. Treat 95% precision, 85% recall per class and zero false alarms on negatives as long-term targets. Compare identical inputs against the live pipeline, including crowded scenes, false alarms, ID continuity and latency. Ask before production changes. Report missing files, failed checks and next actions.

## Optional connections

Local startup from backup needs no connectors. In ChatGPT Settings → Apps, connect GitHub if available and grant only the needed repository. Use a collaborator's own authorized account when collaborating. Render and MongoDB Atlas are optional for cloud administration only. Use their dashboards in your own session if connectors are unavailable. Never authorize production access in someone else's chat account. The deployment reference is poultrysense.onrender.com and the Atlas database is poultrysense.

[ChatGPT apps](https://help.openai.com/en/articles/11487775-connected-apps-in-chatgpt) · [GitHub connection](https://help.openai.com/en/articles/11145903-connecting-github-to-chatgpt)

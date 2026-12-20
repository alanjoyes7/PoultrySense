# PoultrySense online • Render and MongoDB Atlas

[Dashboard](https://poultrysense.onrender.com/dashboard) · [Contributor page](https://poultrysense.onrender.com/contribute) · [Database health](https://poultrysense.onrender.com/health)

The cloud deployment uses one FastAPI process and a MongoDB Atlas database named `poultrysense`. Browser access, the farm ledger, contributions and invitation codes continue to work when the owner’s laptop is off. Free Render hosting can sleep while idle. The first visit after a break may take time. This is a small pilot. Check your [Render usage](https://dashboard.render.com/) and [Atlas usage](https://cloud.mongodb.com/) before adding more data.

## Camera on a phone or computer

1. Open [the hosted dashboard](https://poultrysense.onrender.com/dashboard) directly in an up-to-date browser. Use the farm key or a camera pass.
2. In Overview, tap **Start camera**. Allow camera access and wait for the first model load (about 22 MB including the runtime). The browser prefers the rear camera. Use the switch for selfies if available.
3. Keep the tab visible and screen awake. Changing tabs, switching dashboard pages or locking the phone can stop capture. Press **Stop camera** when finished. The first pilot model can miss birds and mistake other objects for eggs. Verify counts visually.
4. Preview runs on your device. The owner can drag a box around a fixed nest and enable **Save counts to farm** on **one device only**. Stable egg counts feed the shared production ledger. Avoid simultaneous publishing from another camera or laptop worker. Switching cameras resets saving. Guests only get detection previews.
5. For a guest, use **Request access** on the login screen. In **Settings → Demo requests**, the owner verifies the requester, selects **Grant camera access**, copies the invitation and sends it privately. There is no automatic email. Anyone holding that pass can use the preview for seven days. Replace or revoke a pass, or delete its request, to end access. Active tabs recheck access every 30 seconds. Downloaded model copies cannot be recalled.

## Public site and login

[The public homepage](https://poultrysense.onrender.com/) uses an illustrative camera frame. **Sign in** opens `/dashboard`. The Dockerfile copies the frontend into the server image. FastAPI serves HTML, `/static` and `/api` from one domain. Redeploy the same service for frontend or backend changes.

**Request a demo** stores a name and email in the instance's private inbox. Check **Settings → Demo requests**, follow up manually and delete each contact when finished. This does not send email or schedule a meeting. Farm reset leaves requests intact. The inbox holds 250 contacts with up to 10 submissions per minute across the single worker.

In [Atlas](https://www.mongodb.com/docs/atlas/security-add-mongodb-users/), edit the database user `poultrysense_web`. Under **Specific Privileges** add `readWrite` for database `poultrysense` with collection empty. Remove the built-in all-database role before saving. Check that sign-in and saving alert limits still work.

## Owner workflow

1. Open the dashboard link above. Use your administrator access key from the private local `.env`. Never send that key or the device key to contributors.
2. Open **Settings → Video contributions → Start sharing**. The hosted link ends in `/contribute`. Share it with the upload code privately. Stop sharing to revoke invitations. Starting again issues new codes at the same URL.
3. Friends can send MP4 or MOV files up to **24 MiB each**. Only upload permitted, non-sensitive footage. Cloud clips appear in Settings after **Refresh inbox**. Download only trusted clips. Inspect each locally before adding it to `videos/`. Remove its cloud copy after verifying a local backup. Deletion is permanent.
4. Run the update command in the project folder. Review the new boxes, save all frames and wait for the completed ZIP.

```powershell
Set-Location 'D:\Mini Project'
.\.edge\Scripts\python vision/update_dataset.py
```

5. In cloud Settings select the reviewed **PoultrySense-Shed.zip** (up to 48 MiB). This replaces the previous hosted archive. Upload only when you have permission to distribute every included image. The upload does not train a model.
6. Enable training downloads. Send the separate training code only to trusted trainers. They can fetch the ZIP and notebook in the contribution page and run the notebook in their own Google Colab account. Revoking a code cannot remove files that someone already downloaded.
7. **Reset farm records** removes the cloud flock, events, readings and egg ledger, and restores alert thresholds. Uploaded files and invitations are separate. Stop sharing separately. A local SQLite reset never changes cloud data.

## Camera

For the optional separate Python camera pipeline, run the existing vision worker on the laptop or shed computer connected to the camera. Confirm the URL is your own HTTPS service before transmitting the device credential. The command targets the original PoultrySense service. If you are using a different deployment, substitute your own verified HTTPS origin without a path. Run this from the project folder in a private PowerShell window.

```powershell
$env:FARM_URL = 'https://poultrysense.onrender.com'
$env:DEVICE_TOKEN = ((Get-Content .env | Where-Object { $_ -match '^DEVICE_TOKEN=' }) -split '=', 2)[1].Trim()
.\.edge\Scripts\python vision/monitor.py --source 0 --select-nest --publish
```

Press Q to exit and close that terminal. Start with an empty fixed tray. Only counts and events go to the API. When the camera computer is off, the web service still receives contributions but has no new webcam observations. The standalone preview with no publish flag is useful for offline tests.

## Keep access limited

Use the dedicated PoultrySense Atlas project for this app only. In **Database & Network Access → Database Users**, edit the application user. Under **Specific Privileges** choose `readWrite` for `poultrysense` with the collection field empty. Remove the broader `readWriteAnyDatabase` built-in role before saving. Verify that the dashboard and uploads still work. Keep a separate, restricted user for unrelated services. The Atlas organization’s AI client access is separate from the Render service account.

The two Singapore ranges supplied during setup are `74.220.52.0/24` and `74.220.60.0/24`. Verify current values in Render if network access changes. Never grant global IP access to troubleshoot a failure.

## Deployment configuration

- Use the private GitHub repository, Docker runtime, Singapore, one worker, Free compute. Render must have read access to this repository. The image contains app code and a blank training notebook. No recordings or credentials are baked in.
- Set `ADMIN_TOKEN` and `DEVICE_TOKEN` to different random alphanumeric values (at least 32 characters each). Store them and `MONGODB_URI` in Render environment variables. Set `REQUIRE_MONGO=1` and `PORT=8000`. Never put secrets in source, screenshots, build arguments or the service URL.
- Use a restricted Atlas user with readWrite on `poultrysense` only. The connection string should use the Atlas SRV hostname, URI-encoded password and `authSource=admin`. Allow only the service's outbound IP ranges from **Render → Connect → Outbound** in Atlas Network Access. Update these if the region or the provider’s ranges change.
- `/live` checks the process. `/health` must return an OK response with storage set to mongodb before using the app. A pending database configuration disables farm writes. Unauthenticated `/api/state` returns 401 when ready.
- Without `MONGODB_URI` on the local laptop, `start.py` uses the existing SQLite database. Cloud and local data are independent. There is no silent migration or synchronization. A local `MONGO_PASSWORD` alone does not switch databases.
- MongoDB collections hold hens, readings, events, settings and the egg ledger. Sensor readings and events expire after roughly 90 days. GridFS holds clips and the latest reviewed ZIP. A 200 MiB combined media budget leaves space for records and indexes. Leave room for both archives when replacing a ZIP. This is a guardrail, not a guarantee that the cluster cannot fill. Back up valuable records independently.
- The free tiers have shared resource limits. See [Render Free](https://render.com/docs/free) and [Atlas free cluster limits](https://www.mongodb.com/docs/atlas/reference/free-shared-limitations/). If the service is suspended, check account quotas and cluster status before debugging the camera.

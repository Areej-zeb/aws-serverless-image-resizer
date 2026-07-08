# Image Resizing Pipeline on AWS
Areej Zeb

> **What this project does:** any image uploaded to an S3 bucket is automatically resized
> into three sizes (small/medium/large) by a Lambda function and stored in a second bucket.
> A scheduled cron job empties the output bucket at end of day. The whole thing is built
> with least-privilege IAM.

---

## Architecture at a glance

```
[Upload image] → uploads bucket → (S3 event) → resize Lambda → resized bucket
                                                                     ↑
                          EventBridge cron @ EOD → cleanup Lambda ───┘
```

| Service | Category | Role in this project |
|---|---|---|
| Amazon S3 | Storage | Source (uploads) and destination (resized) buckets |
| AWS Lambda | Compute | Resize function + cleanup function |
| AWS IAM | Security | Least-privilege roles for each function |
| Amazon EventBridge Scheduler | Management | The EOD cron job |
| Amazon CloudWatch Logs | Monitoring | Execution logs used for verification/debugging |

---

## Step 1: Create the two S3 buckets (Storage)

![Uploads Bucket](screenshots/image.png)
![Resized Bucket](screenshots/image-1.png)

- **What the screenshots show:** 

(a) creating bucket `ce-sbx-areej-uploads` with
  "Global namespace" and "Block all public access" ON; 

(b) both buckets(`ce-sbx-areej-uploads`, `ce-sbx-areej-resized`) in the S3 bucket list, both in eu-north-1.
- **What this step does:** creates the source bucket (originals land here) and the
  destination bucket (thumbnails land here).
- **Why it's needed:** these are the storage endpoints of the pipeline. **Two separate
  buckets** prevent the resizer from re-triggering itself on its own output.

---

## Step 2: Create the resize Lambda's IAM role + policy (Security)

- **What the screenshots show:** 

(a) creating an IAM role with trusted entity **AWS service → Lambda**;

![IAM Role to resize](screenshots/image-2.png)
  
(b) the inline JSON policy `resize-lambda-least-privilege` granting
  only `s3:GetObject` on uploads, `s3:PutObject` on `resized/*`, and log writes to its own
  log group.

  ![Resize policy](screenshots/image-3.png)
- **What this step does:** defines the identity the resize function runs as, and exactly
  what it can do.
- **Why it's needed:** this is the core of least privilege, the function can read originals
  and write thumbnails, but has **no delete permission anywhere** and can't touch any other
  bucket.

---

## Step 3: Create the cleanup Lambda's IAM role + policy (Security)

![Cleanup policy](screenshots/image-4.png)

- **What the screenshot shows:** the inline JSON policy `cleanup-lambda-least-privilege`
  granting only `s3:ListBucket` (restricted to `resized/*`), `s3:DeleteObject` on
  `resized/*`, and log writes.
- **What this step does:** defines the identity the cleanup function runs as.
- **Why it's needed:** this is the most safety-critical role. The uploads bucket appears
  **nowhere** in it, so the cleanup job is physically incapable of deleting the originals,
  the source images are protected by the *absence* of a permission.

---

## Step 4 — Create the resize Lambda function (Compute)

- **What the screenshots show:** 

![Resize function](screenshots/image-5.png)

(a) the function `resize-image-function-AZ` (Python 3.12,
  x86_64) with the resize code deployed; 

![Dest ENV Var](screenshots/image-6.png)

(b) the `DEST_BUCKET = ce-sbx-areej-resized`
  environment variable; 
  
![resize ppillow layer](screenshots/image-7.png)

(c) the attached Pillow layer (`Klayers-p312-Pillow`).
- **What this step does:** creates the function that reads an image and produces 3 sizes
  using the Pillow library.
- **Why it's needed:** this is the compute that does the actual resizing work. The Pillow
  layer supplies the imaging library that isn't in the base runtime.

---

## Step 5: Wire the S3 trigger (Event-driven glue)

- **What the screenshots show:** 

![add trigger](screenshots/image-8.png)

(a) adding an **S3 trigger** on the uploads bucket for
  "All object create events"; 
  
![event notificaation](screenshots/image-9.png)

(b) the resulting event notification on the uploads bucket
  pointing to `resize-image-function-AZ`.
- **What this step does:** connects uploads to the resize function so an upload
  automatically invokes it.
- **Why it's needed:** this is what makes the pipeline automatic. It also auto-creates a
  resource policy allowing **only that one bucket** to invoke the function.

---

## Step 6: Test the resize function (Verification)

- **What the screenshots show:** 

![logs of resze](screenshots/image-10.png)

(a) CloudWatch logs showing `Wrote resized/small|medium|
  large/...` and success; 
  
![folders](screenshots/resized-folders.png)

(b) the resized bucket containing `small/`, `medium/`, `large/`
  folders.
- **What this step does:** proves the upload → resize → output flow works end to end.
- **Why it's needed:** verification before automating anything. (This step also surfaced and
  fixed the missing-Pillow-layer and log-permission issues)

---

## Step 7: Create + test the cleanup Lambda (Compute)

- **What the screenshots show:** 

![cleanup function](screenshots/image-11.png)

(a) the function `cleanup-resized-bucket-AZ` with the
  cleanup code and `BUCKET_TO_EMPTY` env var; 
  
![test logs](screenshots/image-12.png)

(b) a manual test result showing
  `Deleted N objects from ce-sbx-areej-resized`.
- **What this step does:** creates and hand-tests the function that empties `resized/*`.
- **Why it's needed:** the cleanup logic must be proven correct **manually before** it's
  ever attached to an automated schedule.

---

## Step 8: Create the EOD schedule / cron job (Management)

- **What the screenshots show:** 

![scheduler cron to cleanup](screenshots/image-13.png)

(a) an EventBridge Scheduler schedule
  `eod-empty-resized-bucket-AZ` with a cron expression, timezone **Asia/Karachi**;

![cleanup lambda](screenshots/image-14.png)

  (b) its target set to invoke the cleanup Lambda.
- **What this step does:** creates the recurring "cron" job that empties the resized bucket
  at end of day.
- **Why it's needed:** fulfils the "empty bucket at EOD" requirement. Note: region
  (Stockholm) and schedule timezone (Karachi) are independent — the region is where
  resources run; the timezone is the local business clock the cron uses.

---

## Step 9: Verify the schedule fires, then disable/delete it (Critical teardown)

- **What the screenshots show:** 

![cleanup fired](screenshots/image-15.png)

(a) proof the schedule fired — cleanup logs
  `Deleted N objects` and the resized bucket empty while uploads is untouched;

![disabled](screenshots/image-16.png)
(b) the schedule state showing **Disabled** (to be deleted per manager decision).
- **What this step does:** verifies the automated job works, then neutralizes it so it
  cannot run unattended.
- **Why it's needed:** this is the core safety requirement — a live recurring delete job is
  exactly the "unintended charges/data loss" risk. Verifying then disabling/deleting closes
  that risk. (Disabled is reversible and preserves the config for review; deletion is the
  original instruction, pending manager sign-off.)

---

## Least-privilege summary

| Identity | Can do | Cannot do |
|---|---|---|
| resize role | Read uploads, write `resized/*`, write own logs | Delete anything, touch other buckets, list buckets |
| cleanup role | List + delete `resized/*`, write own logs | Touch the uploads bucket at all |
| S3 → Lambda trigger | Invoke resize only from the uploads bucket | Invoke from anywhere else |
| Scheduler → Lambda | Invoke cleanup only | — |

---

## Troubleshooting log (issues hit and fixed)

| Symptom | Cause | Fix |
|---|---|---|
| "log group does not exist" / no logs | Function names had `-AZ`; policy log ARNs didn't | Updated log ARNs to match function names |
| `No module named 'PIL'` | Pillow not in base runtime | Attached `Klayers-p312-Pillow` layer |
| Cleanup `AccessDenied on ListBucket` | Code listed whole bucket; policy allowed only `resized/*` | Added `Prefix="resized/"` to the code (tightened code, not policy) |
| "lily.jpg missing" scare | Console caching glitch | Confirmed present after refresh; automation can't delete uploads by design |

---

## Final state

| Component | State |
|---|---|
| uploads + resized buckets | Active |
| resize function + S3 trigger | Active |
| cleanup function | Active (idle) |
| EOD schedule | **Disabled** |
| IAM roles | Active (least-privilege) |

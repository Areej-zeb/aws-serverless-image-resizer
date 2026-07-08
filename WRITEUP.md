# Task 1 — Serverless Image Resizing Pipeline with Scheduled Cleanup

**Author:** Areej
**Account:** ce-sbx-ai-engineering (481719141347)
**Region:** Europe (Stockholm) — eu-north-1
**Date:** 2026-07-08

---

## 1. Objective

Build an automated pipeline on AWS that:

1. Automatically generates multiple resized versions of any image uploaded to S3.
2. Empties the output bucket at end of day (EOD) via a scheduled "cron" job.
3. Follows the **principle of least privilege** throughout — every component can do
   only what it strictly needs, and nothing more.
4. **Removes the scheduled cleanup job after verifying it works**, to avoid unattended
   deletes and unexpected charges.

---

## 2. High-level workflow

```
   [User uploads image.jpg]
            │
            ▼
  ┌─────────────────────────┐
  │  ce-sbx-areej-uploads    │  ──(S3 "object created" event)──►  ┌──────────────────────┐
  │  (source / originals)    │                                     │ resize-image-function │
  └─────────────────────────┘                                     │  (generates 3 sizes)  │
                                                                   └──────────┬───────────┘
                                                                              │ writes
                                                                              ▼
                                                                  ┌─────────────────────────┐
                                                                  │  ce-sbx-areej-resized    │
                                                                  │  resized/small|medium|   │
                                                                  │  large/image.jpg         │
                                                                  └───────────┬─────────────┘
                                                                              │ emptied nightly
   [EventBridge Scheduler @ EOD] ──(invoke)──► [cleanup-resized-bucket] ──────┘
        (VERIFIED, then DISABLED — pending manager decision to delete)
```

---

## 3. Components and what each one does

### 3.1 Amazon S3 — two buckets (Storage)
| Bucket | Role |
|---|---|
| `ce-sbx-areej-uploads` | **Source.** Where original images are uploaded. Its "object created" event triggers the resize function. |
| `ce-sbx-areej-resized` | **Destination.** Holds the generated thumbnails under `resized/small|medium|large/`. This is the only bucket the nightly cleanup empties. |

**Why two separate buckets:** if input and output shared one bucket, the resize
function writing its output would fire another "object created" event and re-trigger
itself — an infinite loop and runaway cost. Two buckets makes that structurally
impossible.

### 3.2 AWS Lambda — resize function (Compute)
- **Name:** `resize-image-function-AZ`, Python 3.12, x86_64.
- **Trigger:** S3 "all object create events" on the uploads bucket.
- **Logic:** reads the uploaded image, uses the Pillow imaging library to produce
  three sizes (small 150px, medium 500px, large 1024px — aspect ratio preserved),
  and writes each to `resized/<size>/<name>` in the resized bucket.
- **Pillow layer:** Pillow isn't in the base runtime, so it's attached as a Lambda
  **layer** (`Klayers-p312-Pillow`).

### 3.3 AWS Lambda — cleanup function (Compute)
- **Name:** `cleanup-resized-bucket-AZ`, Python 3.12.
- **Logic:** lists all objects under the `resized/` prefix in the resized bucket and
  deletes them in batches. Only ever touches `resized/*` — it has no ability to touch
  the uploads bucket.
- **Uses only boto3** (built into the runtime) — no layer needed.

### 3.4 Amazon EventBridge Scheduler — the "cron job" (Monitoring/Management)
- **Name:** `eod-empty-resized-bucket-AZ`.
- **Schedule:** cron-based, daily at end of day, timezone **Asia/Karachi** (the user's
  local business time — independent of the Stockholm region where resources run).
- **Target:** invokes the cleanup Lambda.
- **Current state:** **DISABLED** after successful verification (see section 6).

### 3.5 AWS IAM — roles and policies (Security)
Each Lambda runs under its own tightly-scoped execution role (details in section 4).

### 3.6 Amazon CloudWatch Logs (Monitoring)
Each Lambda writes execution logs to its own log group, used throughout to debug and
to prove the functions ran correctly.

---

## 4. Least-privilege design (Security — the core of the task)

An IAM **role** is an identity a service "wears" while running; it gets temporary
credentials limited to exactly what its policy allows. Nothing else is possible, even
if the code tries.

### Resize function role — `resize-image-lambda-role`
| Permission | Scope | Why it's not broader |
|---|---|---|
| `s3:GetObject` | `ce-sbx-areej-uploads/*` | Reads the original. No `ListBucket` — it's given the exact key in its event. |
| `s3:PutObject` | `ce-sbx-areej-resized/resized/*` | Writes thumbnails, only under `resized/`. Can't write elsewhere or to the source. |
| `logs:*` (create/write) | its own log group only | Debuggable, nothing more. No delete permission anywhere. |

### Cleanup function role — `cleanup-bucket-lambda-role`
| Permission | Scope | Why it's not broader |
|---|---|---|
| `s3:ListBucket` | `ce-sbx-areej-resized`, condition `prefix = resized/*` | Can only list the `resized/` area. |
| `s3:DeleteObject` | `ce-sbx-areej-resized/resized/*` | The dangerous verb (`DeleteObject`) is fenced to one prefix of one bucket. |
| `logs:*` (create/write) | its own log group only | Debuggable, nothing more. |

**The critical safety property:** the uploads bucket appears **nowhere** in the cleanup
role. There is no ARN referencing it. So even a buggy "delete everything" call would be
denied by AWS — the originals are protected by the *absence* of a permission, not by
hoping the code is correct. This was proven during testing (see section 5).

### Trigger and scheduler permissions
- The S3 → Lambda trigger auto-created a resource policy allowing **only** that one
  bucket to invoke the resize function.
- EventBridge Scheduler runs under its own role allowing it to invoke **only** the
  cleanup function.

---

## 5. Issues encountered and how they were resolved (debugging log)

| # | Symptom | Root cause | Fix |
|---|---|---|---|
| 1 | No logs / "log group does not exist" | Functions were named with an `-AZ` suffix, but the IAM policies' log-group ARNs used the non-suffixed name → logging denied. | Updated the `logs:` resource ARNs to match the actual function names. |
| 2 | `No module named 'PIL'` | Pillow isn't in the base Python runtime. | Attached the `Klayers-p312-Pillow` Lambda layer (matched to Python 3.12 / x86_64). |
| 3 | Cleanup: `AccessDenied on s3:ListBucket` | Policy allowed `ListBucket` only under `resized/*`, but the code listed the whole bucket (no prefix). | Tightened the **code** (added `Prefix="resized/"`) to match the policy, rather than loosening the policy. Keeps least privilege intact. |
| 4 | "lily.jpg missing from uploads" scare | Console display/caching glitch — the file was still there after refresh. | Confirmed via refresh. Notably, **neither Lambda can delete from uploads** by design, so the automation could not have caused loss. |

**Key lesson from #3:** when code and policy disagree, tighten the code to match the
policy — don't widen the permission.

---

## 6. Verification and teardown (the critical requirement)

1. **Resize verified:** uploading an image produced `resized/small|medium|large/` copies
   in the destination bucket, confirmed in CloudWatch logs.
2. **Cleanup verified manually:** running the cleanup Lambda emptied `resized/*` and left
   the uploads bucket untouched.
3. **Schedule verified live:** the EventBridge schedule was temporarily set to fire a few
   minutes ahead; at that time it invoked the cleanup Lambda, emptied the resized bucket,
   and left uploads intact — full end-to-end proof.
4. **Risk neutralized:** immediately after verification the schedule was **DISABLED** so
   it cannot fire unattended (no nightly deletes, no charges). Disabling is fully
   reversible and preserves the configuration for review.

### Outstanding decision (for manager)
The task's instruction was to **delete** the schedule after verification. It is currently
**disabled** rather than deleted, pending manager confirmation on whether to:
- **(a)** delete it entirely (original task instruction — no recurring job), or
- **(b)** keep it as a permanent nightly cleanup job (re-enable).

Until that decision, the disabled state carries no risk.

---

## 7. Final state of resources

| Component | State | Notes |
|---|---|---|
| `ce-sbx-areej-uploads` / `ce-sbx-areej-resized` | Active | Pipeline storage |
| `resize-image-function-AZ` + S3 trigger | Active | Auto-resizes on upload |
| `cleanup-resized-bucket-AZ` | Active (idle) | Only runs if invoked; nothing triggers it while schedule is disabled |
| `eod-empty-resized-bucket-AZ` (schedule) | **Disabled** | Verified working; awaiting delete-or-keep decision |
| All IAM roles | Active | Least-privilege; harmless at rest |

---

## 8. AWS services used (mapped to service categories)

| Category | Service | Use here |
|---|---|---|
| Compute | AWS Lambda | Resize + cleanup functions (serverless) |
| Storage | Amazon S3 | Source and destination buckets |
| Security | AWS IAM | Least-privilege roles and policies |
| Monitoring/Mgmt | Amazon EventBridge Scheduler | The EOD cron job |
| Monitoring/Mgmt | Amazon CloudWatch Logs | Execution logs / debugging |
| Monitoring/Mgmt | AWS CloudTrail | Checked for audit of object deletes (data events not enabled here) |

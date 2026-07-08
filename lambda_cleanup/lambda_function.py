import os
import boto3

s3 = boto3.client("s3")

BUCKET = os.environ["BUCKET_TO_EMPTY"]
PREFIX = os.environ.get("PREFIX", "resized/")

def lambda_handler(event, context):
    deleted_count = 0
    paginator = s3.get_paginator("list_objects_v2")

    for page in paginator.paginate(Bucket=BUCKET, Prefix=PREFIX):
        contents = page.get("Contents", [])
        if not contents:
            continue

        objects_to_delete = [{"Key": obj["Key"]} for obj in contents]

        s3.delete_objects(
            Bucket=BUCKET,
            Delete={"Objects": objects_to_delete, "Quiet": True},
        )
        deleted_count += len(objects_to_delete)

    print(f"Deleted {deleted_count} objects from {BUCKET}")
    return {"statusCode": 200, "body": f"Deleted {deleted_count} objects from {BUCKET}"}

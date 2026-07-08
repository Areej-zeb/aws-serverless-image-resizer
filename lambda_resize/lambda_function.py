import os
import urllib.parse
import boto3
from PIL import Image
import io

s3 = boto3.client("s3")

DEST_BUCKET = os.environ["DEST_BUCKET"]

# (name, max_width, max_height)
SIZES = [
    ("small", 150, 150),
    ("medium", 500, 500),
    ("large", 1024, 1024),
]

def lambda_handler(event, context):
    for record in event["Records"]:
        src_bucket = record["s3"]["bucket"]["name"]
        src_key = urllib.parse.unquote_plus(record["s3"]["object"]["key"])

        response = s3.get_object(Bucket=src_bucket, Key=src_key)
        image_bytes = response["Body"].read()
        content_type = response.get("ContentType", "image/jpeg")

        try:
            image = Image.open(io.BytesIO(image_bytes))
            image_format = image.format or "JPEG"
        except Exception as e:
            print(f"Skipping {src_key}: not a valid image ({e})")
            continue

        for size_name, max_w, max_h in SIZES:
            resized = image.copy()
            resized.thumbnail((max_w, max_h))

            buffer = io.BytesIO()
            resized.save(buffer, format=image_format)
            buffer.seek(0)

            dest_key = f"resized/{size_name}/{src_key}"

            s3.put_object(
                Bucket=DEST_BUCKET,
                Key=dest_key,
                Body=buffer,
                ContentType=content_type,
            )
            print(f"Wrote {dest_key} to {DEST_BUCKET}")

    return {"statusCode": 200, "body": "Resize complete"}

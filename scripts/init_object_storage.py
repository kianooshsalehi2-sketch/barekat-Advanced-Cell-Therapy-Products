#!/usr/bin/env python3
"""Idempotently create the configured object-storage bucket before API startup."""
from __future__ import annotations

import os
import time

import boto3
from botocore.client import Config
from botocore.exceptions import ClientError, EndpointConnectionError


def main() -> None:
    endpoint = os.environ.get("S3_ENDPOINT", "http://minio:9000")
    access_key = os.environ.get("S3_ACCESS_KEY", "")
    secret_key = os.environ.get("S3_SECRET_KEY", "")
    bucket = os.environ.get("S3_BUCKET", "barekat-cell-therapy")
    region = os.environ.get("S3_REGION", "us-east-1")

    if not access_key or not secret_key:
        raise RuntimeError("S3_ACCESS_KEY and S3_SECRET_KEY must be configured")

    client = boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name=region,
        config=Config(signature_version="s3v4"),
    )

    last_error: Exception | None = None
    for attempt in range(1, 31):
        try:
            client.head_bucket(Bucket=bucket)
            print(f"Object-storage bucket is ready: {bucket}")
            return
        except ClientError as exc:
            last_error = exc
            code = str(exc.response.get("Error", {}).get("Code", ""))
            status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if code in {"404", "NoSuchBucket", "NotFound"} or status == 404:
                try:
                    client.create_bucket(Bucket=bucket)
                    client.head_bucket(Bucket=bucket)
                    print(f"Created object-storage bucket: {bucket}")
                    return
                except ClientError as create_error:
                    create_code = str(
                        create_error.response.get("Error", {}).get("Code", "")
                    )
                    if create_code in {"BucketAlreadyOwnedByYou", "BucketAlreadyExists"}:
                        client.head_bucket(Bucket=bucket)
                        print(f"Object-storage bucket already exists: {bucket}")
                        return
                    last_error = create_error
                    if create_code in {"AccessDenied", "InvalidAccessKeyId", "SignatureDoesNotMatch"}:
                        raise
            elif code in {"AccessDenied", "InvalidAccessKeyId", "SignatureDoesNotMatch"}:
                raise
        except EndpointConnectionError as exc:
            last_error = exc

        print(f"Object storage not ready (attempt {attempt}/30): {last_error}")
        time.sleep(2)

    raise RuntimeError(f"Object storage did not become ready: {last_error}") from last_error


if __name__ == "__main__":
    main()

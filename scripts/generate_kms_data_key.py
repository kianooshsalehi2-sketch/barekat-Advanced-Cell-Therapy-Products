#!/usr/bin/env python3
"""Generate an AES-256 data key without requesting plaintext from AWS KMS."""

import argparse
import base64
import json

import boto3


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate an AES-256 PHI data key wrapped by AWS KMS; print ciphertext only."
    )
    parser.add_argument("--kms-key-id", required=True, help="KMS key ARN or alias")
    parser.add_argument("--region", required=True, help="AWS region, e.g. eu-central-1")
    parser.add_argument("--label", required=True, help="PHI key ID, 1-32 safe characters")
    args = parser.parse_args()

    import re

    if not re.fullmatch(r"[A-Za-z0-9._-]{1,32}", args.label):
        parser.error("--label must contain 1-32 letters, digits, dot, underscore or hyphen")

    client = boto3.client("kms", region_name=args.region)
    # This API does not return plaintext key material at all.
    # The same context is required by the runtime Decrypt call, binding the wrapped
    # key to this application, purpose, and application-level key ID.
    response = client.generate_data_key_without_plaintext(
        KeyId=args.kms_key_id,
        KeySpec="AES_256",
        EncryptionContext={
            "application": "barekat-cell-therapy",
            "purpose": "phi-encryption",
            "key_id": args.label,
        },
    )
    ciphertext_b64 = base64.b64encode(response["CiphertextBlob"]).decode("ascii")
    print("PHI_ENCRYPTION_KEY_PROVIDER=aws_kms")
    print(f"PHI_ENCRYPTION_KMS_KEY_ID={args.kms_key_id}")
    print(f"AWS_REGION={args.region}")
    print(f"PHI_ENCRYPTION_ACTIVE_KEY_ID={args.label}")
    print("PHI_ENCRYPTION_KEYS_JSON=" + json.dumps({args.label: ciphertext_b64}))
    print("Grant the runtime identity kms:Decrypt and the key-generation identity kms:GenerateDataKeyWithoutPlaintext.")


if __name__ == "__main__":
    main()

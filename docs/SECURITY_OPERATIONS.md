# CellForge Security Operations — Authentication and PHI

## Authentication

- API authentication is required by default in every environment.
- Public self-registration is disabled by default.
- Only an authenticated administrator can create accounts or assign roles.
- The initial administrator is provisioned only by the one-time local CLI `scripts/create_admin.py`.
- The dashboard keeps an access token in page memory only; reloading clears the session.

## Provision the first administrator

Apply migrations, then run the one-time CLI from the project root:

```powershell
python scripts/create_admin.py --email admin@example.org --full-name "CellForge Administrator"
```

The script asks for the password without echoing it, acquires a database transaction lock, and refuses to create another bootstrap admin.

## PHI encryption

Staging and production refuse startup unless `PHI_ENCRYPTION_ENABLED=true` and a valid AES-256 keyring is configured.

- `PHI_ENCRYPTION_KEYS`: JSON map of key IDs to base64-encoded 32-byte keys.
- `PHI_ENCRYPTION_ACTIVE_KEY_ID`: key ID used for new writes.
- Keep previous key IDs in the keyring until all records and objects encrypted with those keys have been re-encrypted.
- Store keys only in a secrets manager / protected deployment secret store. Never commit live keys.

The application encrypts patient HLA/antigen profiles, design details, simulation outcomes, treatment protocol values, batch result payloads, and JSON objects using AES-256-GCM. Database ciphertext includes a key ID. Object ciphertext is authenticated against its object key. Authentication-tag failures and plaintext found in protected storage fail closed. S3 errors do not silently downgrade to local storage.

### Existing data cutover

1. Take and verify a database and object-storage backup.
2. Configure the keyring in the deployment secrets store.
3. Apply migration `003`; it requires PHI encryption to be enabled and encrypts existing database values in place.
4. Run `python scripts/re_encrypt_storage.py --apply` for existing objects after running its dry-run and reviewing the generated report.
5. Verify encrypted read-back for database and object storage, then perform a restore test before accepting real patient data.
6. Retain previous key IDs until every database row, object, and backup that uses them has been handled.

This application-level keyring is not evidence of KMS/HSM custody, hardware-backed key generation, separation of duties, or independently witnessed key rotation. Production KMS/HSM integration and independent audit evidence remain separate controls.

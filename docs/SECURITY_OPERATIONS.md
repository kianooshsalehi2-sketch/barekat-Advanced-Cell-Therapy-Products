# CellForge Security Operations — Authentication

## Default security behavior

- API authentication is required by default in development, staging, and production.
- Public self-registration is disabled by default.
- Only a user with the `admin` role can provision other accounts or assign roles.
- Anonymous requests to protected resources must receive HTTP 401. Authenticated users without the required role must receive HTTP 403.
- Staging and production refuse to start when `AUTH_REQUIRED` is false, when the JWT signing key is weak/default, or when public self-registration is enabled.
- The dashboard keeps the access token in page memory only. Reloading the page clears the session and requires a fresh login.

## Provision the first administrator

There is intentionally no public "first user becomes admin" behavior.

1. Apply database migrations.
2. Run the one-time CLI from the project root (or an API image with the project installed):

   ```powershell
   python scripts/create_admin.py --email admin@example.org --full-name "CellForge Administrator"
   ```

   In Docker Compose, with the database already running:

   ```powershell
   docker compose run --rm --no-deps api python scripts/create_admin.py --email admin@example.org --full-name "CellForge Administrator"
   ```

3. The script asks for the password without echoing it. It uses a PostgreSQL advisory transaction lock (or SQLite's immediate write transaction), checks that the users table is empty, and inserts a single administrator.
4. Log in to the dashboard with that account. The administrator can then create accounts with the intended roles.

The script must be run only after the database schema migration has completed. It refuses to create a second bootstrap administrator.

## Environment variables

- `AUTH_REQUIRED=true` — mandatory for every deployment.
- `ALLOW_SELF_REGISTRATION=false` — mandatory for staging and production.
- `SECRET_KEY` — generate a unique random value of at least 32 characters for every environment. Never reuse the example value or commit a deployment key.
- `ACCESS_TOKEN_EXPIRE_MINUTES` — accepted range is 5–1440 minutes.

## Verification

The automated tests cover authentication defaults, unauthenticated API rejection, disabled anonymous registration, role assignment by administrators only, and rejection of tampered JWT signatures. The staging smoke workflow generates an ephemeral JWT key and boots the API with authentication enabled.

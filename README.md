> [!WARNING]
> This project is mostly AI generated and created just to test Orcha. (https://github.com/inveniosoftware/orcha)

# AIRDEC Test Tenant

A minimal example tenant that authenticates with the Orcha backend.

## Setup

```bash
# Install dependencies
uv sync

# Generate RSA key pair
uv run python generate_keys.py

# Copy the printed snippet into the server's tenants.json
```

## Run

```bash
uv run fastapi dev main.py --port 3000
```

Then open [http://localhost:3000](http://localhost:3000), paste a PDF URL, and click **Create Workflow**. The workflow status stream is proxied through this app (same-origin) for browser compatibility.

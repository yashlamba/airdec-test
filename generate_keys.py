"""Generate RSA key pair for the test tenant.

Outputs:
  - private_key.pem  (keep secret — used by this tenant to sign JWTs)
  - public_key.pem   (share with the server — add to tenants.json)

Usage:
    python generate_keys.py
"""

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from pathlib import Path


def main():
    """Generate a 2048-bit RSA key pair and save to PEM files."""
    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    # Save private key
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    Path("private_key.pem").write_bytes(private_pem)
    print("✓ private_key.pem (keep secret)")

    # Save public key
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    Path("public_key.pem").write_bytes(public_pem)
    print("✓ public_key.pem (add to server's tenants.json)")

    # Print a snippet ready for tenants.json
    public_key_str = public_pem.decode().replace("\n", "\\n")
    print(f'\nAdd this to tenants.json on the server:\n')
    print(f'  "test-tenant": {{')
    print(f'    "name": "Test Tenant",')
    print(f'    "public_keys": {{')
    print(f'      "test-key-1": "{public_key_str}"')
    print(f'    }}')
    print(f'  }}')


if __name__ == "__main__":
    main()

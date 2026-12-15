"""Generate a local-only self-signed TLS certificate for the Nginx proxy.

The certificate is for local development and testing only. It is written to the
gitignored ``infra/nginx/certs`` directory and must never be used outside a
local environment. No paid certificate authority or external service is used.
"""

from __future__ import annotations

import argparse
import ipaddress
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


def generate(output_dir: Path, cert_name: str, key_name: str) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "UTS OpsPilot Local Dev"),
            x509.NameAttribute(NameOID.COMMON_NAME, "localhost"),
        ]
    )
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=30))
        .add_extension(
            x509.SubjectAlternativeName(
                [
                    x509.DNSName("localhost"),
                    x509.DNSName("host.docker.internal"),
                    x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
                    x509.IPAddress(ipaddress.ip_address("::1")),
                ]
            ),
            critical=False,
        )
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(key, hashes.SHA256())
    )

    (output_dir / cert_name).write_bytes(
        certificate.public_bytes(serialization.Encoding.PEM)
    )
    (output_dir / key_name).write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        default=str(Path(__file__).resolve().parents[2] / "infra" / "nginx" / "certs"),
    )
    parser.add_argument("--cert-name", default="dev.crt")
    parser.add_argument("--key-name", default="dev.key")
    arguments = parser.parse_args()
    generate(Path(arguments.output_dir), arguments.cert_name, arguments.key_name)
    print(f"Wrote {arguments.cert_name} and {arguments.key_name} to {arguments.output_dir}")


if __name__ == "__main__":
    main()

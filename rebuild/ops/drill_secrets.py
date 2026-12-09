"""Generate ephemeral fixtures, using cryptography from the backend development image."""

import base64
import ipaddress
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

root = Path("/drill")
now = datetime.now(UTC)


def certificate(name, destination, issuer=None, signing_key=None, alternative=None):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer or subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=issuer is None, path_length=None), critical=True)
    )
    if alternative:
        builder = builder.add_extension(x509.SubjectAlternativeName([alternative]), critical=False)
    issued = builder.sign(signing_key or key, hashes.SHA256())
    (root / f"{destination}-cert.pem").write_bytes(issued.public_bytes(serialization.Encoding.PEM))
    if issuer is not None:
        (root / f"{destination}-key.pem").write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
    return subject, key


issuer, ca_key = certificate("Disposable drill CA", "ca")
(root / "ca-cert.pem").rename(root / "postgres-ca.pem")
(root / "postgres_ca").write_bytes((root / "postgres-ca.pem").read_bytes())
certificate("postgres", "postgres", issuer, ca_key, x509.DNSName("postgres"))
certificate("127.0.0.1", "web", issuer, ca_key, x509.IPAddress(ipaddress.ip_address("127.0.0.1")))
owner = secrets.token_hex(24)
runtime = secrets.token_hex(24)
suffix = "/schedora?sslmode=verify-full&sslrootcert=/run/secrets/postgres_ca"
for name, value in {
    "postgres-password": owner,
    "owner-database-url": f"postgresql+psycopg://schedora_owner:{owner}@postgres{suffix}",
    "runtime-database-url": f"postgresql+psycopg://schedora_runtime:{runtime}@postgres{suffix}",
    "pgpass": f"postgres:5432:schedora:schedora_owner:{owner}\n",
    "mfa-key": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
    "metrics-token": secrets.token_hex(32),
    "smtp-password": secrets.token_hex(32),
    "grafana-password": secrets.token_hex(32),
}.items():
    (root / name).write_text(value, encoding="utf-8")

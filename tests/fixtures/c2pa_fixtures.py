"""C2PA-signed copies of the synthetic fixtures, made at test time (task M2-03).

`make_ca` generates a throwaway CA and a claim signer with `cryptography`; `sign` signs a copy
of a file with the C2PA SDK. Nothing here is committed: keys and certificates live only in the
test's temporary directory. Tests pass `SigningCa.ca_pem` to `read_c2pa(trust_anchors_pem=...)`
to make that CA trusted; read with the bundled lists, the same files are `Valid` but untrusted.

Keys are random, so signed bytes differ between runs; tests assert properties, not hashes.
"""

from __future__ import annotations

import datetime as dt
import json
import struct
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import c2pa
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

SOURCE_TYPE = "http://cv.iptc.org/newscodes/digitalsourcetype/"
CAPTURE = SOURCE_TYPE + "digitalCapture"
AI = SOURCE_TYPE + "trainedAlgorithmicMedia"
AI_COMPOSITE = SOURCE_TYPE + "compositeWithTrainedAlgorithmicMedia"

# The signed capture values written into the capture fixture's EXIF assertion.
CAPTURE_WHEN = "2024-05-17T14:32:10+02:00"
CAPTURE_EXIF = {
    "@context": {"exif": "http://ns.adobe.com/exif/1.0/"},
    "exif:DateTimeOriginal": "2024-05-17T14:32:10+02:00",
    "exif:OffsetTimeOriginal": "+02:00",
    "exif:GPSLatitude": "46,12.0N",
    "exif:GPSLongitude": "6,9.0E",
}
CAPTURE_LAT = 46.2
CAPTURE_LON = 6.15

_VALID_FROM = dt.datetime(2025, 1, 1, tzinfo=dt.UTC)
_VALID_DAYS = 3650


@dataclass(frozen=True)
class SigningCa:
    """A generated CA (`ca_pem`, the anchor to trust) and its claim signer."""

    name: str
    ca_pem: str
    chain_pem: str  # signer certificate followed by the CA certificate
    key_pem: str


def _name(common_name: str) -> x509.Name:
    return x509.Name(
        [
            x509.NameAttribute(NameOID.COMMON_NAME, common_name),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "IRR Test"),
        ]
    )


def _key_usage(*, sign: bool) -> x509.KeyUsage:
    return x509.KeyUsage(
        digital_signature=sign,
        content_commitment=False,
        key_encipherment=False,
        data_encipherment=False,
        key_agreement=False,
        key_cert_sign=not sign,
        crl_sign=not sign,
        encipher_only=False,
        decipher_only=False,
    )


def make_ca(name: str) -> SigningCa:
    """A CA named `name` and an emailProtection signer it issued (P-256, valid 2025-2035)."""
    ca_key = ec.generate_private_key(ec.SECP256R1())
    until = _VALID_FROM + dt.timedelta(days=_VALID_DAYS)
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(_name(name))
        .issuer_name(_name(name))
        .public_key(ca_key.public_key())
        .serial_number(1)
        .not_valid_before(_VALID_FROM)
        .not_valid_after(until)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(_key_usage(sign=False), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), False)
        .sign(ca_key, hashes.SHA256())
    )
    key = ec.generate_private_key(ec.SECP256R1())
    signer_cert = (
        x509.CertificateBuilder()
        .subject_name(_name(f"{name} Signer"))
        .issuer_name(ca_cert.subject)
        .public_key(key.public_key())
        .serial_number(2)
        .not_valid_before(_VALID_FROM)
        .not_valid_after(until)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(_key_usage(sign=True), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.EMAIL_PROTECTION]), False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), False
        )
        .sign(ca_key, hashes.SHA256())
    )

    def pem(cert: x509.Certificate) -> str:
        return cert.public_bytes(serialization.Encoding.PEM).decode("ascii")

    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode("ascii")
    return SigningCa(name, pem(ca_cert), pem(signer_cert) + pem(ca_cert), key_pem)


def actions(*entries: Mapping[str, Any], label: str = "c2pa.actions") -> dict[str, Any]:
    """An actions assertion holding `entries`."""
    return {"label": label, "data": {"actions": [dict(entry) for entry in entries]}}


def sign(
    source: Path,
    target: Path,
    ca: SigningCa,
    assertions: Sequence[Mapping[str, Any]],
    *,
    ingredients: Sequence[tuple[Mapping[str, Any], Path]] = (),
    remote_url: str | None = None,
    media_type: str = "image/jpeg",
    settings: Mapping[str, Any] | None = None,
    generator: str = "irr-test",
) -> Path:
    """Sign a copy of `source` into `target` with `ca`'s signer; returns `target`.

    `ingredients` are (ingredient JSON, file) pairs; give each a `label` and refer to it from an
    action's `parameters.ingredientIds`, as the SDK requires for opened and placed actions.
    With `remote_url` the manifest is not embedded and the file only points at that URL.
    `settings` are the signing SDK's settings; its trust decides what the ingredients' recorded
    validation results say (by default no anchors: every ingredient is recorded untrusted).
    """
    manifest = {
        "claim_generator_info": [{"name": generator, "version": "1.0"}],
        "title": target.name,
        "assertions": [dict(item) for item in assertions],
    }
    context = c2pa.Context.from_dict(dict(settings)) if settings is not None else None
    builder = c2pa.Builder(manifest) if context is None else c2pa.Builder(manifest, context)
    with builder:
        for ingredient, path in ingredients:
            with path.open("rb") as stream:
                builder.add_ingredient(json.dumps(ingredient), media_type, stream)
        if remote_url is not None:
            builder.set_no_embed()
            builder.set_remote_url(remote_url)
        info = c2pa.C2paSignerInfo(b"es256", ca.chain_pem.encode(), ca.key_pem.encode(), None)
        with (
            c2pa.Signer.from_info(info) as signer,
            source.open("rb") as src,
            target.open("wb") as dst,
        ):
            builder.sign(signer, media_type, src, dst)
    return target


def jpeg_segments(data: bytes) -> list[tuple[int, int, int]]:
    """(marker, offset, length) of each JPEG segment up to the start of scan."""
    segments: list[tuple[int, int, int]] = []
    offset = 2
    while offset + 4 <= len(data):
        marker = data[offset + 1]
        (length,) = struct.unpack(">H", data[offset + 2 : offset + 4])
        segments.append((marker, offset, length))
        if marker == 0xDA:
            break
        offset += 2 + length
    return segments


def corrupt_manifest(signed: Path, target: Path, keep: int = 60) -> Path:
    """A copy of `signed` whose first APP11 (JUMBF) segment keeps its first `keep` payload bytes
    (the C2PA box headers) and has every later byte replaced by a fixed pseudo-random pattern."""
    data = signed.read_bytes()
    _, offset, length = next(s for s in jpeg_segments(data) if s[0] == 0xEB)
    start, end = offset + 4, offset + 2 + length
    junk = bytes((i * 151 + 89) % 256 for i in range(end - start - keep))
    target.write_bytes(data[: start + keep] + junk + data[end:])
    return target


def flip_scan_byte(signed: Path, target: Path, distance: int = 600) -> Path:
    """A copy of `signed` with one byte of the entropy-coded pixel data inverted."""
    data = bytearray(signed.read_bytes())
    _, offset, length = next(s for s in jpeg_segments(bytes(data)) if s[0] == 0xDA)
    position = offset + 2 + length + distance
    data[position] ^= 0xFF
    target.write_bytes(bytes(data))
    return target

"""Issuing side of LayerWise licensing (Paul's PC only): find the private key, sign a key, keep the ledger.

Shared by the command-line tool (make_licence.py) and the Licence Maker window (licence_maker.py).
The private key is looked for, in order: %LAYERWISE_SIGNING_KEY%, layerwise_signing.key next to the
running program, then C:\\dev\\layerwise-keys\\layerwise_signing.key.
"""
from __future__ import annotations

import csv
import os
import re
import secrets
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from layerwise import licence

LEDGER_NAME = "licences.csv"
LEDGER_FIELDS = ["issued", "id", "name", "company", "machine", "expires", "notes", "key"]
MACHINE_RE = re.compile(r"^LW-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}$")


def candidate_key_paths() -> list[Path]:
    paths = []
    env = os.environ.get("LAYERWISE_SIGNING_KEY")
    if env:
        paths.append(Path(env))
    here = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    paths.append(here / "layerwise_signing.key")
    paths.append(Path(r"C:\dev\layerwise-keys\layerwise_signing.key"))
    return paths


def find_private_key() -> Path | None:
    for p in candidate_key_paths():
        if p.exists():
            return p
    return None


def load_private_key(path: Path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519
    priv = serialization.load_pem_private_key(path.read_bytes(), password=None)
    if not isinstance(priv, ed25519.Ed25519PrivateKey):
        raise ValueError("That file is not an Ed25519 private key.")
    pub = priv.public_key().public_bytes_raw().hex()
    if pub != licence.PUBLIC_KEY_HEX:
        raise ValueError("That private key does not match the public key built into LayerWise; keys it signs "
                         "would be rejected by the app.")
    return priv


def normalise_machine(text: str) -> str:
    t = text.strip().upper()
    if t in ("*", "ANY", "ANY PC"):
        return "*"
    t = re.sub(r"[^0-9A-F]", "", t)
    if len(t) == 12:
        t = f"LW-{t[:4]}-{t[4:8]}-{t[8:]}"
    if not MACHINE_RE.match(t):
        raise ValueError("The machine ID should look like LW-1A2B-3C4D-5E6F (from the customer's licence box), "
                         "or * for a key that works on any PC.")
    return t


@dataclass
class Issued:
    id: str
    name: str
    company: str
    machine: str
    issued: date
    expires: date | None
    key: str


def issue(private_key_path: Path, name: str, company: str, machine: str, expires: date | None = None,
          notes: str = "") -> Issued:
    """Sign a key, self-check it, append it to the ledger beside the private key, return it."""
    name = name.strip()
    if not name:
        raise ValueError("A licensee name is needed.")
    machine = normalise_machine(machine)
    if expires is not None and expires <= date.today():
        raise ValueError("The expiry date must be in the future.")
    priv = load_private_key(private_key_path)
    fields = {"v": "1", "id": secrets.token_hex(4).upper(), "name": name, "company": company.strip(),
              "machine": machine, "issued": date.today().isoformat(), "expires": expires.isoformat() if expires else ""}
    body = licence.encode_payload(fields)
    key = licence.pack_key(body, priv.sign(body))
    info = licence.verify_key(key, this_machine=machine if machine != "*" else None)
    ledger = private_key_path.parent / LEDGER_NAME
    new = not ledger.exists()
    with ledger.open("a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(LEDGER_FIELDS)
        w.writerow([fields["issued"], fields["id"], name, fields["company"], machine, fields["expires"] or "never",
                    notes.strip(), key])
    return Issued(info.id, info.name, info.company, info.machine, info.issued, info.expires, key)


def read_ledger(private_key_path: Path) -> list[dict[str, str]]:
    ledger = private_key_path.parent / LEDGER_NAME
    if not ledger.exists():
        return []
    with ledger.open(encoding="utf-8", newline="") as fh:
        return [dict(row) for row in csv.DictReader(fh)]


def email_text(issued: Issued) -> str:
    who = issued.name.split()[0] if issued.name else "there"
    exp = f" It expires on {issued.expires:%d/%m/%Y}." if issued.expires else ""
    where = "this PC" if issued.machine != "*" else "any PC"
    return (f"Hi {who},\n\nThank you for your LayerWise licence. Your key is below; it is for {where} "
            f"({issued.machine if issued.machine != '*' else 'company-wide'}).{exp}\n\n"
            f"{issued.key}\n\n"
            "To activate: open LayerWise, go to Help > Licence (or wait for the licence box), paste the whole key "
            "into the key box and press Activate. Keep this email; the key is your licence.\n\n"
            "Kind regards,\nPaul Sharman\nCDG 3D TECH\n")

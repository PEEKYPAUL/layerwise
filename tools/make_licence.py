r"""Issue a LayerWise licence key (Paul's tool; needs the private signing key, which is NOT in the repo).

    python tools\make_licence.py --name "Jane Smith" --company "Acme Ltd" --machine LW-1A2B-3C4D-5E6F
    python tools\make_licence.py --name "Acme Ltd" --company "Acme Ltd" --machine "*" --expires 2027-10-19

The private key is read from %LAYERWISE_SIGNING_KEY% or C:\\dev\\layerwise-keys\\layerwise_signing.key.
Every key issued is appended to licences.csv next to the private key. The key prints to stdout; paste it
into the customer's email. Verify any key with:  python tools\make_licence.py --check <key>
"""
from __future__ import annotations

import argparse
import csv
import os
import secrets
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from layerwise import licence  # noqa: E402

DEFAULT_KEY = Path(os.environ.get("LAYERWISE_SIGNING_KEY", r"C:\dev\layerwise-keys\layerwise_signing.key"))


def load_private_key(path: Path):
    from cryptography.hazmat.primitives import serialization
    if not path.exists():
        sys.exit(f"Private signing key not found at {path}. Set LAYERWISE_SIGNING_KEY or put it there.")
    return serialization.load_pem_private_key(path.read_bytes(), password=None)


def main() -> None:
    ap = argparse.ArgumentParser(description="Issue or check a LayerWise licence key.")
    ap.add_argument("--name", help="licensee name")
    ap.add_argument("--company", default="", help="company (optional)")
    ap.add_argument("--machine", default="", help="machine ID from the customer's licence dialog, or * for any PC")
    ap.add_argument("--expires", default="", help="YYYY-MM-DD, leave out for a perpetual key")
    ap.add_argument("--check", metavar="KEY", help="verify a key against the public key and print its contents")
    ap.add_argument("--key-file", default=str(DEFAULT_KEY), help="private key path")
    args = ap.parse_args()

    if args.check:
        body, sig = licence.unpack_key(args.check)
        from cryptography.hazmat.primitives.asymmetric import ed25519
        pub = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(licence.PUBLIC_KEY_HEX))
        pub.verify(sig, body)
        info = licence.parse_payload(body)
        print(f"VALID signature. id={info.id} name={info.name!r} company={info.company!r} machine={info.machine} "
              f"issued={info.issued} expires={info.expires or 'never'}")
        return

    if not args.name or not args.machine:
        ap.error("--name and --machine are required (use --machine * for a company-wide key)")
    if args.expires:
        date.fromisoformat(args.expires)
    machine = args.machine.strip().upper() if args.machine.strip() != "*" else "*"
    if machine != "*" and not (machine.startswith("LW-") and len(machine) == 17):
        ap.error("--machine must look like LW-XXXX-XXXX-XXXX or be *")

    priv = load_private_key(Path(args.key_file))
    fields = {"v": "1", "id": secrets.token_hex(4).upper(), "name": args.name, "company": args.company,
              "machine": machine, "issued": date.today().isoformat(), "expires": args.expires}
    body = licence.encode_payload(fields)
    key = licence.pack_key(body, priv.sign(body))
    licence.verify_key(key, this_machine=machine if machine != "*" else None)   # self-check before handing it out

    ledger = Path(args.key_file).parent / "licences.csv"
    new = not ledger.exists()
    with ledger.open("a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["issued", "id", "name", "company", "machine", "expires", "key"])
        w.writerow([fields["issued"], fields["id"], args.name, args.company, machine, args.expires or "never", key])

    print(f"Licence {fields['id']} for {args.name} ({args.company or 'no company'}), machine {machine}, "
          f"expires {args.expires or 'never'}. Logged to {ledger}.\n")
    print(key)


if __name__ == "__main__":
    main()

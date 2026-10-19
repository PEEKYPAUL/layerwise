r"""Issue a LayerWise licence key (Paul's tool; needs the private signing key, which is NOT in the repo).

    python tools\make_licence.py --name "Jane Smith" --company "Acme Ltd" --machine LW-1A2B-3C4D-5E6F
    python tools\make_licence.py --name "Acme Ltd" --company "Acme Ltd" --machine "*" --expires 2027-10-19

The private key is read from %LAYERWISE_SIGNING_KEY% or C:\\dev\\layerwise-keys\\layerwise_signing.key.
Every key issued is appended to licences.csv next to the private key. The key prints to stdout; paste it
into the customer's email. Verify any key with:  python tools\make_licence.py --check <key>
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from layerwise import licence  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import licence_issuer as issuer  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description="Issue or check a LayerWise licence key.")
    ap.add_argument("--name", help="licensee name")
    ap.add_argument("--company", default="", help="company (optional)")
    ap.add_argument("--machine", default="", help="machine ID from the customer's licence dialog, or * for any PC")
    ap.add_argument("--expires", default="", help="YYYY-MM-DD, leave out for a perpetual key")
    ap.add_argument("--notes", default="", help="order / invoice reference for the ledger")
    ap.add_argument("--check", metavar="KEY", help="verify a key against the public key and print its contents")
    ap.add_argument("--key-file", default="", help="private key path (default: the usual places)")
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
    key_path = Path(args.key_file) if args.key_file else issuer.find_private_key()
    if key_path is None or not key_path.exists():
        sys.exit("Private signing key not found. Set LAYERWISE_SIGNING_KEY, pass --key-file, or put "
                 "layerwise_signing.key in C:\\dev\\layerwise-keys.")
    expires = date.fromisoformat(args.expires) if args.expires else None
    try:
        out = issuer.issue(key_path, args.name, args.company, args.machine, expires, args.notes)
    except (ValueError, licence.LicenceError) as exc:
        sys.exit(str(exc))
    print(f"Licence {out.id} for {out.name} ({out.company or 'no company'}), machine {out.machine}, "
          f"expires {out.expires or 'never'}. Logged to {key_path.parent / issuer.LEDGER_NAME}.\n")
    print(out.key)


if __name__ == "__main__":
    main()

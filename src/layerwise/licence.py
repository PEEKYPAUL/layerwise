"""Licensing: a 14 day trial, then a signed licence key.

Keys are signed offline with Ed25519. Paul keeps the private key (outside the repo, see
tools/make_licence.py); the app carries only the public key below and verifies keys without any server.
A key is tied to a machine ID (shown in the licence dialog) or to "*" for a company-wide key, and may
carry an expiry date. Trial state is kept in two places (QSettings and a hidden file in LocalAppData),
tagged with the machine ID, so a reinstall does not restart the clock. Nothing here is uncrackable; it
is proportionate for a paid engineering tool.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QSettings

from layerwise import APP_NAME

PUBLIC_KEY_HEX = "e095b2abb48c3a9f5240993b3e2d70cd0f79b1e72c917102b0b6ea20dc1a8b69"
PREFIX = "LW1-"
FIELDS = ("v", "id", "name", "company", "machine", "issued", "expires")
TRIAL_DAYS = 14
CONTACT_EMAIL = "paul.sharman@cdg.uk.com"
ORG, APP = "CDG 3D TECH", APP_NAME


class LicenceError(Exception):
    pass


@dataclass
class LicenceInfo:
    id: str
    name: str
    company: str
    machine: str          # a machine ID or "*"
    issued: date
    expires: date | None

    @property
    def expired(self) -> bool:
        return self.expires is not None and date.today() > self.expires


@dataclass
class Status:
    state: str            # "licensed", "trial", "expired", "none"
    days_left: int = 0
    licence: LicenceInfo | None = None
    note: str = ""

    @property
    def allowed(self) -> bool:
        return self.state in ("licensed", "trial")


# ---- machine identity ---------------------------------------------------------------------------
def machine_id() -> str:
    """LW-XXXX-XXXX-XXXX from the Windows machine GUID (falls back to the host name)."""
    guid = ""
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                             winreg.KEY_READ | winreg.KEY_WOW64_64KEY)
        guid = str(winreg.QueryValueEx(key, "MachineGuid")[0])
    except Exception:
        guid = platform.node()
    h = hashlib.sha256(f"layerwise:{guid}".encode("utf-8")).hexdigest()[:12].upper()
    return f"LW-{h[:4]}-{h[4:8]}-{h[8:12]}"


# ---- key encoding -------------------------------------------------------------------------------
def _clean(value: str) -> str:
    return value.replace("|", "/").strip()


def encode_payload(fields: dict[str, str]) -> bytes:
    return "|".join(_clean(str(fields[k])) for k in FIELDS).encode("utf-8")


def pack_key(body: bytes, signature: bytes) -> str:
    raw = len(body).to_bytes(2, "big") + body + signature
    b32 = base64.b32encode(raw).decode("ascii").rstrip("=")
    return PREFIX + "-".join(b32[i:i + 6] for i in range(0, len(b32), 6))


def unpack_key(key: str) -> tuple[bytes, bytes]:
    text = key.strip()
    if text.upper().startswith(PREFIX):
        text = text[len(PREFIX):]
    text = "".join(ch for ch in text.upper() if ch.isalnum())
    if not text:
        raise LicenceError("No key entered.")
    if len(text) < 120:
        raise LicenceError("That looks like only part of the key, or the licence number from the email. The full key "
                           f"starts with {PREFIX} and is about 240 characters long; paste all of it.")
    try:
        raw = base64.b32decode(text + "=" * (-len(text) % 8))
    except Exception as exc:
        raise LicenceError("That is not a LayerWise key (bad characters or truncated).") from exc
    if len(raw) < 2 + 64:
        raise LicenceError("That key is too short to be valid.")
    n = int.from_bytes(raw[:2], "big")
    body, sig = raw[2:2 + n], raw[2 + n:]
    if len(body) != n or len(sig) != 64:
        raise LicenceError("That key is damaged (length mismatch).")
    return body, sig


def parse_payload(body: bytes) -> LicenceInfo:
    parts = body.decode("utf-8").split("|")
    if len(parts) != len(FIELDS) or parts[0] != "1":
        raise LicenceError("That key is for a different LayerWise version.")
    f = dict(zip(FIELDS, parts))
    try:
        issued = date.fromisoformat(f["issued"])
        expires = date.fromisoformat(f["expires"]) if f["expires"] else None
    except ValueError as exc:
        raise LicenceError("That key has an unreadable date.") from exc
    return LicenceInfo(id=f["id"], name=f["name"], company=f["company"], machine=f["machine"], issued=issued,
                       expires=expires)


def verify_key(key: str, this_machine: str | None = None) -> LicenceInfo:
    """Signature, machine and expiry checks. Raises LicenceError with a plain-English reason."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric import ed25519
    body, sig = unpack_key(key)
    pub = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(PUBLIC_KEY_HEX))
    try:
        pub.verify(sig, body)
    except InvalidSignature as exc:
        raise LicenceError("That key was not issued for LayerWise, or it has been altered.") from exc
    info = parse_payload(body)
    mid = this_machine or machine_id()
    if info.machine != "*" and info.machine.upper() != mid.upper():
        raise LicenceError(f"That key is for machine {info.machine}; this PC is {mid}. "
                           f"Email {CONTACT_EMAIL} with this machine ID for a key for this PC.")
    if info.expired:
        raise LicenceError(f"That key expired on {info.expires:%d/%m/%Y}. Email {CONTACT_EMAIL} to renew it.")
    return info


# ---- stored state --------------------------------------------------------------------------------
def _settings() -> QSettings:
    return QSettings(ORG, APP)


def _trial_file() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "LayerWise"
    return base / ".trial"


def _stamp(record: dict) -> str:
    body = json.dumps(record, sort_keys=True)
    return hashlib.sha256((PUBLIC_KEY_HEX + body).encode("utf-8")).hexdigest()[:16]


def _read_trial() -> dict | None:
    """The trial record, from whichever store has a valid one (the earliest start wins)."""
    candidates: list[dict] = []
    raw = _settings().value("trial", "")
    for text in (str(raw) if raw else "", _trial_file().read_text(encoding="utf-8") if _trial_file().exists() else ""):
        if not text:
            continue
        try:
            rec = json.loads(text)
            if rec.get("sig") == _stamp({k: v for k, v in rec.items() if k != "sig"}) and rec.get("mid") == machine_id():
                candidates.append(rec)
        except Exception:
            continue
    if not candidates:
        return None
    return min(candidates, key=lambda r: r.get("start", "9999"))


def _write_trial(record: dict) -> None:
    rec = dict(record)
    rec["sig"] = _stamp({k: v for k, v in rec.items() if k != "sig"})
    text = json.dumps(rec, sort_keys=True)
    _settings().setValue("trial", text)
    try:
        f = _trial_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
        if os.name == "nt":
            import ctypes
            ctypes.windll.kernel32.SetFileAttributesW(str(f), 0x02)      # hidden
    except Exception:
        pass


def start_trial() -> Status:
    rec = _read_trial()
    if rec is None:
        today = date.today().isoformat()
        _write_trial({"start": today, "last": today, "mid": machine_id()})
    return status()


def stored_key() -> str:
    return str(_settings().value("licence_key", "") or "")


def activate(key: str) -> LicenceInfo:
    info = verify_key(key)
    _settings().setValue("licence_key", key.strip())
    return info


def deactivate() -> None:
    _settings().remove("licence_key")


def status() -> Status:
    """Licensed beats trial; a trial counts from its recorded start; the clock may not run backwards."""
    key = stored_key()
    if key:
        try:
            return Status("licensed", licence=verify_key(key))
        except LicenceError as exc:
            note = str(exc)
        else:
            note = ""
    else:
        note = ""
    rec = _read_trial()
    if rec is None:
        return Status("none", TRIAL_DAYS, note=note)
    today = date.today()
    start = date.fromisoformat(rec["start"])
    last = date.fromisoformat(rec.get("last", rec["start"]))
    if today < last - timedelta(days=1):
        return Status("expired", 0, note="The system date has gone backwards since LayerWise last ran.")
    if today > last:
        rec["last"] = today.isoformat()
        _write_trial({k: v for k, v in rec.items() if k != "sig"})
    days_left = TRIAL_DAYS - (today - start).days
    if days_left <= 0:
        return Status("expired", 0, note=note)
    return Status("trial", days_left, note=note)


def mailto(mid: str) -> str:
    from urllib.parse import quote
    subject = quote(f"LayerWise licence request ({mid})")
    body = quote(f"Hello Paul,\n\nI would like a LayerWise licence.\n\nMachine ID: {mid}\nName:\nCompany:\n\nThanks")
    return f"mailto:{CONTACT_EMAIL}?subject={subject}&body={body}"


def fmt_date(d: date | datetime | None) -> str:
    return d.strftime("%d/%m/%Y") if d else "never"

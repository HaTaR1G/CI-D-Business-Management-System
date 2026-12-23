"""Issue company-signed account transfer files; never include database credentials."""
import base64
import hashlib
import hmac
import secrets
from pathlib import Path

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import win32crypt

if __package__:
    from . import auth, database
else:
    import auth, database

KEY_FILE = database.HOME_DIR / "account-transfer.key"
PUBLIC = Path(__file__).resolve().parent.parent / "config" / "transfer-public.txt"
FORMAT = b"CID-BOQ-ACCOUNT-1"


def seal(username, verifier):
    signing_key = Ed25519PrivateKey.from_private_bytes(win32crypt.CryptUnprotectData(KEY_FILE.read_bytes(), None, None, None, 0)[1])
    if signing_key.public_key().public_bytes_raw().hex() != PUBLIC.read_text("ascii").strip():
        raise ValueError("Transfer key mismatch")
    salt = bytes.fromhex(verifier.split("$")[2])
    nonce = secrets.token_bytes(12)
    cipher = AESGCM(hashlib.sha256(verifier.encode()).digest())
    payload = salt + nonce + cipher.encrypt(nonce,username.encode(),FORMAT)
    return {"format":FORMAT.decode(),"ticket":base64.b64encode(payload+signing_key.sign(FORMAT+payload)).decode()}


def unseal(ticket, username, password):
    try:
        if not isinstance(ticket,dict) or ticket.get("format")!=FORMAT.decode():
            return False
        data=base64.b64decode(ticket["ticket"],validate=True)
        payload,sig=data[:-64],data[-64:]
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(PUBLIC.read_text("ascii").strip())).verify(sig,FORMAT+payload)
        verifier=auth.password_hash(password,payload[:16])
        name=AESGCM(hashlib.sha256(verifier.encode()).digest()).decrypt(payload[16:28],payload[28:],FORMAT)
        return hmac.compare_digest(name,username.encode())
    except (InvalidSignature,InvalidTag,KeyError,TypeError,ValueError):
        return False


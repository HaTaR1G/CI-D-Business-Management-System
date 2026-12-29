"""Office LAN discovery. A reply is only a routing hint, never a trust anchor."""
from ctypes import windll
from ipaddress import ip_address, ip_network
import json
import secrets
import socket
import ssl
import subprocess
import threading
import time

from . import operations

PORT = 18443
LAN = ip_network("192.168.1.0/24")
QUERY = b"CID1?"
REPLY = b"CID1!"


def in_office(address):
    try:
        ip = ip_address(address)
    except ValueError:
        return False
    return ip in LAN and ip not in (LAN.network_address, LAN.broadcast_address)


def current_address(cfg):
    index = int(cfg["interface"])
    cmd = (
        "$ErrorActionPreference='Stop';[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
        f"$p=Get-NetConnectionProfile -InterfaceIndex {index};"
        f"$ip=Get-NetIPAddress -InterfaceIndex {index} -AddressFamily IPv4 -AddressState Preferred;"
        "[pscustomobject]@{name=$p.Name;addresses=@($ip | Where-Object PrefixLength -eq "
        + str(int(cfg["prefix"])) + " | Select-Object -ExpandProperty IPAddress)} | ConvertTo-Json -Compress"
    )
    try:
        result = subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",cmd],
                                capture_output=True, timeout=8, creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode:
            return None
        state = json.loads(result.stdout.decode("utf-8-sig"))
        if not cfg["network"] or state["name"] != cfg["network"]:
            return None
        if cfg["address"] in state["addresses"]:
            return cfg["address"]
        if cfg["prefix"] == 24 and in_office(cfg["address"]):
            matches = [ip for ip in state["addresses"] if in_office(ip)]
            if len(matches) == 1:
                return matches[0]
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        return None


class AddressWatch:
    """Tells the host when to check its network again.

    Each check starts PowerShell and costs most of a processor second, so the host waits for
    Windows to report an address change and otherwise looks only once a minute.
    """
    SLOW, SOON = 60, 5

    def __init__(self):
        self.changed = threading.Event()
        self.settling = False
        self.listener = threading.Thread(target=self.listen, daemon=True)
        self.listener.start()

    def listen(self):
        # Blocks until the IPv4 address table changes and returns zero; anything else is a failure.
        while not windll.iphlpapi.NotifyAddrChange(None, None):
            self.changed.set()

    def settle(self):
        """Look again shortly: an address may still be starting up or a check may have failed."""
        self.settling = True

    def wait(self):
        soon = self.settling or not self.listener.is_alive()
        self.settling = self.changed.wait(self.SOON if soon else self.SLOW)
        self.changed.clear()
        if self.settling:
            time.sleep(1)  # one reconnection reports several changes together


def respond(allowed):
    while allowed.is_set():
        try:
            listen(allowed)
        except OSError:
            operations.log.warning("Office discovery unavailable. Direct HTTPS remains available.", exc_info=True)
            for _ in range(30):
                if not allowed.is_set():
                    return
                time.sleep(.4)


def listen(allowed):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind(("", PORT))  # Windows directed broadcasts
            sock.settimeout(.4)
            while allowed.is_set():
                try:
                    data, peer = sock.recvfrom(128)
                    if (len(data) == len(QUERY)+16 and data.startswith(QUERY)
                            and peer[1] >= 1024 and in_office(peer[0]) and allowed.is_set()):
                        sock.sendto(REPLY + data[len(QUERY):], peer)
                except (TimeoutError, ConnectionResetError):
                    continue
                except OSError as error:
                    if getattr(error, "winerror", None) != 10040:  # oversized datagram
                        raise
    except OSError:
        if allowed.is_set():
            raise


def candidates(identity, deadline):
    nonce = secrets.token_bytes(16)
    seen = set()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
            route.connect((identity, PORT))
            local = route.getsockname()[0]
        if not in_office(local):
            return
        sock.bind((local, 0))
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.sendto(QUERY + nonce, (str(LAN.broadcast_address), PORT))
        while len(seen) < 4:
            left = deadline - time.monotonic()
            if left <= 0:
                return
            sock.settimeout(left)
            try:
                data, (address, port) = sock.recvfrom(128)
            except TimeoutError:
                return
            if port == PORT and data == REPLY + nonce and in_office(address) and address not in seen:
                seen.add(address)
                yield address


def for_profile(profile, upstream):
    host, port, context = upstream
    if port == PORT and in_office(host) and profile.get("certificate"):
        return Endpoint(host, context, ssl.PEM_cert_to_DER_cert(profile["certificate"]))


class Endpoint:
    def __init__(self, identity, context, certificate):
        self.identity = self.last = identity
        self.context = context
        self.certificate = certificate
        self.lock = threading.Lock()
        self.retry_after = 0

    def dial(self, address, deadline):
        with socket.create_connection((address, PORT), timeout=max(.01, deadline-time.monotonic())) as raw:
            raw.settimeout(max(.01, deadline-time.monotonic()))
            tls = self.context.wrap_socket(raw, server_hostname=self.identity)
        if tls.getpeercert(binary_form=True) != self.certificate:
            tls.close()
            raise ssl.SSLCertVerificationError("Unexpected CI&D server certificate")
        return tls

    def connect(self):
        # Only retry the handshake. Never replay a submitted request.
        previous = self.last
        try:
            return self.dial(previous, time.monotonic()+1.6)
        except OSError:
            pass
        with self.lock:
            if self.last == previous:
                if time.monotonic() < self.retry_after:
                    raise OSError("Waiting for the office host")
                deadline = time.monotonic()+2.0
                try:
                    for address in candidates(self.identity, deadline):
                        try:
                            tls = self.dial(address, min(deadline, time.monotonic()+1))
                        except OSError:
                            continue
                        self.last = address
                        return tls
                    raise OSError("No verified office host replied")
                except OSError:
                    self.retry_after = time.monotonic()+3
                    raise
        return self.dial(self.last, time.monotonic()+1.6)

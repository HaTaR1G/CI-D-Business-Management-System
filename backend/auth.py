"""Local application accounts and short-lived login sessions."""
from collections import deque
from http.cookies import SimpleCookie, CookieError
import hashlib
import hmac
import json
import secrets
import threading
import time
if __package__:
    from . import http_input
else:
    import http_input

ITERATIONS = 600_000
# Failed sign-ins allowed per minute: one computer on one account, one computer in total, and one
# account from computers that have not signed in to it since the server started.
PAIR_LIMIT, ADDRESS_LIMIT, ACCOUNT_LIMIT = 8, 40, 30
FAILURE_KEYS = 2000
USER_SCHEMA = "CREATE TABLE app_users(username VARCHAR(128) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin PRIMARY KEY,password_hash VARCHAR(200) NOT NULL,active BOOLEAN NOT NULL DEFAULT TRUE) ENGINE=InnoDB"
_sessions = {}
_failures = {}
_pending = {}
_lock = threading.Lock()
_login_slots = threading.BoundedSemaphore(4)
_known = deque(maxlen=200)  # (address,name) pairs that signed in since the server started


def password_hash(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt.hex()}${digest.hex()}"


def token(request):
    cookies = SimpleCookie()
    try:
        cookies.load(request.headers.get("Cookie",""))
        return cookies["cid_login"].value
    except (CookieError,KeyError):
        return ""


def respond(request, status, cookie=""):
    request.send_response(status)
    request.send_header("Cache-Control","no-store")
    request.send_header("Content-Length","0")
    if cookie:
        request.send_header("Set-Cookie","cid_login="+cookie+"; Path=/; HttpOnly; SameSite=Strict"+("; Secure" if getattr(request.server,"hosted",False) else ""))
    request.end_headers()


def revoke(request):
    with _lock:
        entry=_sessions.pop(token(request),None)
    return entry if entry and entry[0]>time.monotonic() else None


def reserve_attempt(key,limit=8):
    with _lock:
        cutoff = time.monotonic()-60
        for expired in [item for item,attempts in _failures.items() if attempts[-1]<=cutoff]:
            del _failures[expired]
        attempts = _failures.get(key,())
        pending = _pending.get(key,0)
        if sum(stamp>cutoff for stamp in attempts)+pending>=limit:
            return False
        _pending[key] = pending+1
        return True


def release_attempt(key,rejected):
    with _lock:
        remaining=_pending[key]-1
        if remaining:
            _pending[key]=remaining
        else:
            del _pending[key]
        if rejected:
            # A full table drops its oldest entry, so that nobody can lock everyone else out.
            if len(_failures)>=FAILURE_KEYS and key not in _failures:
                del _failures[min(_failures,key=lambda item:_failures[item][-1])]
            _failures.setdefault(key,deque(maxlen=ADDRESS_LIMIT)).append(time.monotonic())


def confirm_password(user,password):
    if not isinstance(password,str) or not 1<=len(password)<=256:
        raise http_input.RequestError(400,"Enter your current account password")
    key="recovery:"+user["id"]
    if not reserve_attempt(key):
        raise http_input.RequestError(429,"Too many verification attempts. Try again shortly.")
    rejected=False
    try:
        rejected=not matches(password,user["verifier"])
        if rejected:
            raise http_input.RequestError(403,"Current account password is incorrect")
        with _lock:
            _failures.pop(key,None)
    finally:
        release_attempt(key,rejected)


def lookup_account(request, cursor, db, transfer, form):
    from . import identities
    name,password = form["username"],form["password"]
    with cursor(db) as (cur,mysql):
        cur.execute(
            "SELECT u.password_hash,i.id,i.username,i.session_version FROM app_users u "
            "JOIN app_identities i ON i.account_key=u.username WHERE u.active=1 AND i.login_key="
            + ("%s" if mysql else "?"), (name.casefold(),),
        )
        row = cur.fetchone()
        if row or getattr(request.server,"hosted",False):
            return row
        ticket = form.get("transfer")
        companion = getattr(request.server,"activation_file",None)
        if ticket is None and companion:
            try:
                if companion.stat().st_size<=6000:
                    ticket=json.loads(companion.read_text("utf-8-sig"))
            except (OSError,ValueError):
                pass
        if ticket is None:
            return None
        if mysql:
            cur.execute("SELECT GET_LOCK('cid_boq_account_activation',5)")
            if cur.fetchone()[0]!=1:
                raise http_input.RequestError(409,"Account activation is busy")
            cur.execute("SELECT username FROM app_users LIMIT 1 FOR UPDATE")
        else:
            cur.execute("BEGIN IMMEDIATE")
            cur.execute("SELECT username FROM app_users LIMIT 1")
        if cur.fetchone() is not None or not transfer.unseal(ticket,name,password):
            return None
        verifier = password_hash(password)
        marks = "%s,%s" if mysql else "?,?"
        cur.execute("INSERT INTO app_users(username,password_hash) VALUES ("+marks+")",(name,verifier))
        ident = identities.add(cur,mysql,name,name,identities.ADMIN)
        return verifier,ident,name,0


def login(request, cursor, db, transfer):
    try:
        form=http_input.json_body(request,8192)
        name,password=form["username"],form["password"]
        if not isinstance(name,str) or not isinstance(password,str) or not 0<len(name)<=128 or name!=name.strip() or not 0<len(password)<=256:
            return respond(request,400)
        name.encode("utf-8")
        password.encode("utf-8")
    except http_input.RequestError as error:
        return respond(request,error.status)
    except (KeyError,ValueError,TypeError):
        return respond(request,400)

    # Failures are counted per computer, so guessing from one cannot block the same account elsewhere.
    address=(getattr(request,"client_address",None) or ("local",))[0]
    pair=(address,name.casefold())
    limits=[(("address",address),ADDRESS_LIMIT),(pair,PAIR_LIMIT)]
    if pair not in _known:
        limits.append((("account",name.casefold()),ACCOUNT_LIMIT))
    reserved=[]
    rejected=False
    try:
        for key,limit in limits:
            if not reserve_attempt(key,limit):
                return respond(request,429)
            reserved.append(key)
        if not _login_slots.acquire(blocking=False):
            return respond(request,429)
        try:
            row=lookup_account(request,cursor,db,transfer,form)
            stored=row[0] if row else ""
            try:
                salt=bytes.fromhex(stored.split("$")[2])
                if len(salt)!=16:raise ValueError()
            except (IndexError,ValueError):
                salt=bytes(16)
            candidate=password_hash(password,salt)
            if not hmac.compare_digest(stored.encode(),candidate.encode()):
                rejected=True
                return respond(request,401)
            from .management import mark
            with cursor(db) as (cur,mysql):
                mark(cur,mysql,dict(username=row[2],id=row[1]),"login")
            session=secrets.token_urlsafe(32)
            now=time.monotonic()
            with _lock:
                for item in [item for item,entry in _sessions.items() if entry[0]<=now]:
                    del _sessions[item]
                _sessions.pop(token(request),None)
                _sessions[session]=(now+8*3600,row[1],stored,row[3])
                _failures.pop(pair,None)
                if pair not in _known:_known.append(pair)
            return respond(request,204,session)
        finally:
            _login_slots.release()
    finally:
        for key in reserved:
            release_attempt(key,rejected)


if __name__=="__main__":
    from getpass import getpass
    password=getpass("New password: ")
    if not password or password!=getpass("Confirm password: "):
        raise SystemExit("Passwords are empty or do not match")
    print(password_hash(password))


def session_for(request):
    with _lock:
        key=token(request)
        entry=_sessions.get(key)
        if entry and entry[0]<=time.monotonic():
            _sessions.pop(key,None)
            return None
        return entry


def matches(password, stored):
    try:
        salt=bytes.fromhex(stored.split("$")[2])
        return hmac.compare_digest(password_hash(password,salt).encode(),stored.encode())
    except (ValueError,IndexError):
        return False



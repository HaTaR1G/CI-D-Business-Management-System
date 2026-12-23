"""Identity and personal data. Roles and signature grants never come from the browser."""
import base64
import io
import re
import json
from PIL import Image, ImageOps, UnidentifiedImageError
from . import workflow

FIELDS = {"fullName": 150, "position": 120, "department": 120, "email": 254, "phone": 50}

def read(cur, mysql, user):
    cur.execute("SELECT payload,revision FROM app_profiles WHERE username=" + ("%s" if mysql else "?"), (user["accountKey"],))
    row = cur.fetchone()
    if row:
        return {**json.loads(row[0]), "revision": row[1]}
    default = user["defaultName"]
    return {**dict.fromkeys(FIELDS, ""), "fullName": default, "avatar": "", "revision": 0}

def image_url(value):
    if not value:
        return ""
    if len(value) > 700000 or not re.fullmatch(r"data:image/(jpeg|png);base64,[a-zA-Z0-9+/=]+", value):
        raise ValueError("Use a PNG or JPEG up to 500 KB")
    try:
        with Image.open(io.BytesIO(base64.b64decode(value.split(",")[1], validate=True)), formats=("PNG","JPEG")) as im:
            if im.width * im.height > 12000000:
                raise ValueError("Image too large")
            im.thumbnail((320,320))
            out = io.BytesIO()
            ImageOps.exif_transpose(im).convert("RGB").save(out, "JPEG", quality=88)
            return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()
    except (OSError, Image.DecompressionBombError, UnidentifiedImageError) as exc:
        raise ValueError("Invalid profile image") from exc

def update(cur, mysql, user, body):
    if set(body) != set(FIELDS) | {"avatar","revision"} or type(body["revision"]) is not int:
        raise ValueError("Invalid profile fields")
    if not all(isinstance(body[k],str) and len(body[k]) <= limit for k,limit in FIELDS.items()):
        raise ValueError("Profile text too long")
    if not isinstance(body["avatar"],str) or not body["fullName"].strip():
        raise ValueError("Name required")
    if body["email"] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",body["email"]):
        raise ValueError("Invalid email")
    previous = read(cur,mysql,user)
    if previous["revision"] != body["revision"]:
        raise workflow.Conflict("Profile changed. Reopen your profile.")
    clean = {k:body[k].strip() for k in FIELDS}
    clean["avatar"] = body["avatar"] if body["avatar"] == previous["avatar"] else image_url(body["avatar"])
    payload = json.dumps(clean, ensure_ascii=False)
    m = "%s" if mysql else "?"
    name = user["accountKey"]
    if previous["revision"]:
        cur.execute(f"UPDATE app_profiles SET payload={m},revision=revision+1 WHERE username={m}",(payload,name))
    else:
        cur.execute(f"INSERT INTO app_profiles(username,payload,revision) VALUES ({m},{m},1)", (name,payload))
    return {**clean, "revision":previous["revision"]+1}

"""Presentation options shared by preview and exports."""
import hashlib
import json
import re

DEFAULTS = {"website":"","header":"","footer":"","standardInfo":"","terms":"","bank":"",
            "font":"Leelawadee UI","fontSize":"10.3","accent":"#A74717","layout":"auto","template":"classic"}
FONTS=("Leelawadee UI","Tahoma","Arial","Segoe UI")
LAYOUTS=("auto","portrait","landscape")
TEMPLATES=("classic","compact")


def valid(value):
    if not isinstance(value,dict) or set(value)-set(DEFAULTS):
        raise ValueError("Invalid document settings")
    document={**DEFAULTS,**value}
    for key,entry in document.items():
        if not isinstance(entry,str) or len(entry)>1000:
            raise ValueError("Invalid document setting: "+key)
    if document["font"] not in FONTS or document["layout"] not in LAYOUTS or document["template"] not in TEMPLATES:
        raise ValueError("Invalid font, layout or template")
    if not re.fullmatch(r"[0-9]{1,2}(\.[0-9]{1,2})?",document["fontSize"]) or not 8<=float(document["fontSize"])<=15:
        raise ValueError("Document font size must be in the range 8–15 pt")
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}",document["accent"]):
        raise ValueError("Invalid document colour")
    if document["website"] and not re.fullmatch(r"https?://[^\s<>]{1,253}",document["website"]):
        raise ValueError("Website must start with HTTP or HTTPS")
    return document


def revision(settings):
    return hashlib.sha256(json.dumps(settings,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

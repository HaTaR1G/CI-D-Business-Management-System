"""Bounded request input shared by the desktop proxy and application."""
import json
import math
import re

SURROGATE = re.compile(r"[\ud800-\udfff]")


class RequestError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def body(request, limit):
    lengths = request.headers.get_all("Content-Length", [])
    if len(lengths) != 1 or request.headers.get("Transfer-Encoding") is not None:
        raise RequestError(400, "A single Content-Length is required")
    if not lengths[0].isascii() or not lengths[0].isdecimal():
        raise RequestError(400, "Invalid Content-Length")
    try:
        size = int(lengths[0])
    except ValueError as error:
        raise RequestError(400, "Invalid Content-Length") from error
    if not 0 < size <= limit:
        raise RequestError(413, "Request is empty or too large")
    data = request.rfile.read(size)
    if len(data) != size:
        raise RequestError(400, "Incomplete request")
    return data


def json_body(request, limit):
    if request.headers.get_content_type() != "application/json":
        raise RequestError(415, "Expected JSON")
    try:
        value=json.loads(body(request, limit).decode("utf-8-sig"),object_pairs_hook=unique_fields,
                         parse_constant=invalid_number, parse_float=finite_number)
        validate_unicode(value)
        return value
    except RequestError:
        raise
    except (ValueError, RecursionError) as error:
        raise RequestError(400, "Invalid JSON") from error


def unique_fields(pairs):
    result={}
    for key,value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key]=value
    return result


def validate_unicode(value):
    if isinstance(value,str) and SURROGATE.search(value):
        raise ValueError("Unpaired Unicode surrogate")
    if isinstance(value,dict):
        for key,item in value.items():
            validate_unicode(key)
            validate_unicode(item)
    elif isinstance(value,list):
        for item in value:
            validate_unicode(item)


def invalid_number(value):
    raise ValueError("Non-finite JSON number")


def finite_number(value):
    result=float(value)
    if not math.isfinite(result):
        invalid_number(value)
    return result

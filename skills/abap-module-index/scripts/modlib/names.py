"""
names.py -- abapGit filename parsing, and name repair for the opaque object types.

The naive parser (`ls | awk '{print $NF}'`, or splitting on whitespace in any form)
silently corrupts every filename containing a space, and abapGit emits plenty of them
because it pads compound keys to a fixed width:

    'extsys         a1b2c3d4e5f60718293a4b5c6.sicf.xml'
    'zc_mm_foo_cds       0001.iwsv.xml'
    '991000ZXX_WM_FOO                    .iatu.xml'

A large estate typically has a couple of hundred of these. Parsed by whitespace they
become object names like 'a1b2c3d4e5f60718293a4b5c6' and '0001', which
is how SICF nodes and OData services end up in an inventory under hash names.

The correct rule is simple: ABAP object names cannot contain a dot, and abapGit always
emits '<name>.<type>[.<subtype>].<ext>'. So the type is the SECOND dot-token,
unconditionally, and the name is the first -- spaces included.

Namespaces. A slash cannot appear in a file name, so abapGit writes the object
'/ACME/CL_ORDER' as '#acme#cl_order.clas.abap'. The code that USES the object writes
'/acme/cl_order'. Unless the file name is turned back into the slash form the object
and every reference to it are two different names, and a namespaced T-Code, its program
and its class come out as three unrelated rows.
"""

import re

_WS = re.compile(r"\s+")

# Types whose on-disk name is a padded compound key or a generated hash. Their
# human-readable name has to be recovered from the XML payload.
REPAIR_TAGS = {
    "sicf": ["ICF_NAME", "ORIG_NAME", "URL"],
    "iwsv": ["SERVICE_NAME", "TECHNICAL_NAME"],
    "iwmo": ["MODEL_NAME", "TECHNICAL_NAME"],
    "iwvb": ["VOCABULARY_NAME", "TECHNICAL_NAME"],
    "iatu": ["TEMPLATE_NAME", "PROGRAM"],
    "tobj": ["OBJECT"],
    "sush": ["NAME"],
    # 'zmm         zmmbarcode.aqqu.xml' -> ZMMBARCODE (the query), not 'ZMM ZMMBARCODE'
    "aqqu": ["QNUM"],
}

# Namespaces whose objects are CUSTOM code in this estate ('/ACME/'). Set once per run
# from the site config (naming.custom_namespaces) by Config. A namespace that is not
# listed is custom only when the name after it starts with a custom prefix
# ('/NS/ZFOO'), and standard otherwise ('/IWFND/...').
_CUSTOM_NAMESPACES = ()


def set_custom_namespaces(namespaces):
    """Register the site's own namespaces, normalised to '/NAME/'."""
    global _CUSTOM_NAMESPACES
    out = []
    for ns in namespaces or ():
        ns = "/" + str(ns).strip().strip("/").upper() + "/"
        if len(ns) > 2 and ns not in out:
            out.append(ns)
    _CUSTOM_NAMESPACES = tuple(out)


def custom_namespaces():
    return _CUSTOM_NAMESPACES


def namespace_of(name):
    """'/ACME/CL_ORDER' -> '/ACME/'; '' when the name carries no namespace."""
    n = (name or "").upper()
    if n.startswith("/"):
        end = n.find("/", 1)
        if end > 1:
            return n[:end + 1]
    return ""


def from_file_name(raw):
    """abapGit file-name form -> object name form: '#acme#cl_order' -> '/acme/cl_order'."""
    return raw.replace("#", "/") if raw.startswith("#") else raw


class ParsedName:
    __slots__ = ("filename", "raw_name", "object_type", "subtype", "ext")

    def __init__(self, filename, raw_name, object_type, subtype, ext):
        self.filename = filename
        self.raw_name = raw_name
        self.object_type = object_type
        self.subtype = subtype
        self.ext = ext

    @property
    def object_name(self):
        """Uppercased name with padding runs collapsed and the namespace restored.

        The padding is positional, not semantic, so 'extsys         a1b2c3d4...'
        collapses to 'EXTSYS A1B2C3D4...' -- stable and non-lossy. For the opaque
        types the name a consultant would recognise comes from repair_name().
        """
        return _WS.sub(" ", from_file_name(self.raw_name)).strip().upper()

    def __repr__(self):
        return f"ParsedName({self.object_name!r}, {self.object_type!r})"


_TYPE_SHAPE = re.compile(r"^[a-z0-9]{3,5}$")


def make_parser(known_types):
    """Return parse(filename) -> ParsedName|None for one set of known object types."""
    known = {t.lower() for t in known_types}

    def parse(filename):
        parts = filename.split(".")
        if len(parts) < 3:
            return None
        raw_name, otype = parts[0], parts[1].lower()
        if not raw_name or otype not in known:
            return None
        subtype = ".".join(parts[2:-1]) if len(parts) > 3 else ""
        return ParsedName(filename, raw_name, otype, subtype, parts[-1].lower())

    return parse


def unknown_type_of(filename, known_types):
    """(object name, TYPE) for a file shaped like an abapGit object whose type the
    knowledge base does not list; None for anything else (a README, a .gitignore).

    Counted as 'unparsed' and nothing more, such an object would leave the index
    without a trace while the reconciliation still closed."""
    parts = filename.split(".")
    if len(parts) < 3 or not parts[0]:
        return None
    otype = parts[1].lower()
    if not _TYPE_SHAPE.match(otype) or otype in known_types:
        return None
    if parts[-1].lower() not in ("xml", "abap", "json", "asddls", "asddlxs", "asbdef",
                                 "asdcls", "baseinfo", "acds", "asddlxs", "sqlscript"):
        return None
    return _WS.sub(" ", from_file_name(parts[0])).strip().upper(), otype.upper()


def is_main_file(parsed):
    """True for the object's own definition file, not a sub-part.

    Counts objects without double-counting: a function group is one object across its
    ~7 include files, a class one object across locals/testclasses.
    """
    return parsed.subtype == ""


def repair_name(parsed, tag_values):
    """Best human-readable name for an opaque object, given its extracted XML tags."""
    for tag in REPAIR_TAGS.get(parsed.object_type, ()):
        val = (tag_values.get(tag) or "").strip()
        if val:
            return val.upper() if not val.startswith("/") else val
    return parsed.object_name


def is_custom(name, prefixes=("Z", "Y")):
    """Custom-namespace test.

    'ZFOO' counts. '/NS/ZFOO' counts. '/NS/CL_FOO' counts only when '/NS/' is one of the
    site's own namespaces (naming.custom_namespaces); a bare '/IWFND/...' does not.
    """
    if not name:
        return False
    n = name.upper()
    if n.startswith("/"):
        end = n.find("/", 1)
        if end < 0:
            return False
        if n[:end + 1] in _CUSTOM_NAMESPACES:
            return len(n) > end + 1
        n = n[end + 1:]
    if bool(n) and n[0] in tuple(p.upper() for p in prefixes):
        return True
    # Customer infotypes are numbered 9000-9999 and their generated objects carry no Z/Y:
    # module pool MP9nnn00 and its includes MP9nnn10..50 (also screen includes such as
    # MP900300_STATUS_100O01), dialog module RP_9nnn. They are customer objects -- without
    # this the walk from MP900000 never reaches MP900010..MP900050.
    return bool(_CUST_INFOTYPE.match(n))


_CUST_INFOTYPE = re.compile(r"^(MP9\d{3}|RP_9\d{3}|PS9\d{3}|PA9\d{3}|P9\d{3}$|HRPAD9\d{3})")


def strip_namespace(name):
    """'/NS/ZFOO' -> 'ZFOO'; 'ZFOO' -> 'ZFOO'."""
    n = (name or "").upper()
    if n.startswith("/"):
        end = n.find("/", 1)
        if end > 0:
            return n[end + 1:]
    return n

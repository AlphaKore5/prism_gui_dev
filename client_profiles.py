"""One intern, several clients: the list of clients, and which one this window belongs to.

Every client has a home folder of their own, <base>/.prism/clients/<id>, holding their own .prism. The engine works
out its paths from "~" when it is imported, so a client is chosen once, when Prism starts (`--client <id>`), and
switching means starting Prism again. That is what makes it impossible for two clients' data to mix.

Nothing here happens on an ordinary customer's Prism: without an intern key there is no list and no client.
Standard library only, and safe to import before "~" is settled (main.py does).
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil

_LIST = "interns.json"
_base = ""                       # the home folder "~" meant before a client was opened
_client: dict = {}               # the client this process belongs to, if any
leaving = False                  # True once another Prism has been started in place of this one


def _user_dir() -> str:
    return os.path.join(_base or os.path.expanduser("~"), ".prism")


def _read() -> dict:
    try:
        with open(os.path.join(_user_dir(), _LIST), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(data: dict) -> None:
    from licensing import store
    os.makedirs(_user_dir(), mode=0o700, exist_ok=True)
    store.write_json(os.path.join(_user_dir(), _LIST), data)


# ── who is signed in, and where we are ───────────────────────────────────────
def signed_in() -> bool:
    return bool(_read().get("intern_id"))


def intern_name() -> str:
    return str(_read().get("name") or "")


def clients() -> list[dict]:
    return [c for c in _read().get("clients") or [] if isinstance(c, dict) and _ok_id(c.get("id"))]


def current() -> dict:
    """The client this window belongs to, or {} in an ordinary Prism and on the client screen."""
    return _client


def base_user_dir() -> str:
    """The .prism that holds every client, for Uninstall."""
    return _user_dir()


def _ok_id(value) -> bool:
    return bool(re.fullmatch(r"[0-9a-f]{12}", str(value or "")))


def _home(client_id: str) -> str:
    if not _ok_id(client_id):
        raise ValueError("not a client id")
    return os.path.join(_user_dir(), "clients", client_id)


def enter(argv: list[str]) -> dict:
    """Open the client named by `--client <id>`. Call before anything reads "~". Only a client already on this
    intern's list can be opened, so the argument cannot point Prism at any other folder."""
    global _base, _client
    if _client:                     # a second call would take the client's home for the intern's own
        return _client
    wanted = argv[argv.index("--client") + 1:][:1] if "--client" in argv else []
    found = next((c for c in clients() if [c["id"]] == wanted), None) if signed_in() else None
    if found is None:
        return {}
    import channel
    home = _home(found["id"])
    os.makedirs(os.path.join(home, ".prism"), mode=0o700, exist_ok=True)
    _base, _client = os.path.expanduser("~"), found
    channel._install_hook(home)
    return found


def files_dir() -> str:
    """Where this client's finished files go, somewhere the intern can see them. "" when no client is open."""
    if not _client:
        return ""
    import channel
    desktop = os.path.join(channel.real_home(), "Desktop")
    if os.name == "nt":                     # OneDrive moves the Desktop: ask Windows where it really is
        try:
            from PySide6.QtCore import QStandardPaths
            desktop = QStandardPaths.writableLocation(QStandardPaths.DesktopLocation) or desktop
        except Exception:                               # noqa: BLE001
            pass
    return os.path.join(desktop, "Prism Clients", _client.get("folder") or _client["id"])


# ── keys ─────────────────────────────────────────────────────────────────────
def key_account() -> str:
    """The password-store slot for the open client's licence key. "" means the ordinary one."""
    return _slot(_client["id"]) if _client else ""


def _slot(client_id: str) -> str:
    return f"licence-key:{client_id}"


def intern_key() -> str:
    """Raises ServerError when it cannot be read: going on without it would open the client as an ordinary customer,
    using one of their seats and outliving a stopped intern."""
    import licensing
    from licensing import secretstore
    data = _read()
    key = secretstore.fetch_key(f"intern-key:{data.get('intern_id')}") or str(data.get("key") or "")
    if not key:
        raise licensing.ServerError("INTERN_KEY", "Your intern key could not be read on this computer. "
                                                  "Ask Alphakore for a new one.")
    return key


def forget_keys() -> None:
    """Every key interns mode saved on this computer. For Uninstall."""
    from licensing import secretstore
    for slot in [_slot(c["id"]) for c in clients()] + [f"intern-key:{_read().get('intern_id')}"]:
        secretstore.forget_key(slot)


# ── the intern ───────────────────────────────────────────────────────────────
def _check(key: str, timeout: int, retries: int) -> dict:
    import app_meta
    import licensing
    return licensing.client.call("/v1/intern/check", {
        "key": key, "device_fp": licensing.device_fingerprint(),
        "hostname_label": licensing._hostname()}, app_version=app_meta.VERSION, timeout=timeout, retries=retries)


def sign_in(key: str) -> str:
    """Sign the intern in on this computer. Raises licensing.ServerError / Unreachable. Returns their name."""
    from licensing import keyformat, secretstore
    key = keyformat.normalise(key)
    who = _check(key, 45, 1)        # the person is waiting, and a sleeping server takes this long to wake
    data = _read()
    data.update(intern_id=who["intern_id"], name=who["name"])
    data["key"] = "" if secretstore.store_key(key, f"intern-key:{who['intern_id']}") else key
    _write(data)
    return who["name"]


def still_allowed() -> str:
    """"" when the intern may work, otherwise the server's reason. No internet counts as allowed: the client's own
    licence still decides what runs."""
    import licensing
    try:
        _check(intern_key(), 8, 0)
    except licensing.ServerError as e:
        return "" if e.code == "RATE_LIMITED" else e.message
    except licensing.Unreachable:
        pass
    return ""


def sign_out() -> None:
    """Back to an ordinary Prism. Clients must be removed first, so none is left behind unseen."""
    if clients():
        raise ValueError("Remove the clients first.")
    forget_keys()
    try:
        os.remove(os.path.join(_user_dir(), _LIST))
    except FileNotFoundError:
        pass


# ── the clients ──────────────────────────────────────────────────────────────
def _folder_name(name: str, taken: set[str]) -> str:
    """The client's name as a folder name Windows also accepts, not used by another client."""
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", name)
    clean = " ".join(clean.split())[:60].strip(" .") or "Client"
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)", clean):
        clean += " client"
    out, n = clean, 2
    while out.lower() in taken:
        out, n = f"{clean} {n}", n + 1
    return out


def add(key: str, name: str = "") -> dict:
    """Open a client with their licence key and put them on the list. Raises ServerError / Unreachable / TokenError.
    Adding a client twice refreshes the one already there."""
    import app_meta
    import licensing
    from licensing import client, keyformat, keys, store, token
    key = keyformat.normalise(key)
    fp = licensing.device_fingerprint()
    answer = client.activate(key, fp, app_version=app_meta.VERSION, hostname_label=licensing._hostname(),
                             intern_key=intern_key())
    claims = token.verify(answer["token"], device_fp=fp, public_keys=keys.public_keys())
    data = _read()
    listed = clients()
    found = next((c for c in listed if c.get("license_id") == answer["license_id"]), None)
    if found is None:
        name = " ".join(name.split()) or str(claims.get("cust") or "Client")
        found = {"id": secrets.token_hex(6), "license_id": answer["license_id"], "name": name,
                 "folder": _folder_name(name, {str(c.get("folder", "")).lower() for c in listed})}
        listed.append(found)
    elif name.strip():
        found["name"] = " ".join(name.split())
    there = os.path.join(_home(found["id"]), ".prism")
    os.makedirs(there, mode=0o700, exist_ok=True)
    own_id = os.path.join(_user_dir(), "device_id")     # a computer without a built-in id must be the same one everywhere
    if os.path.isfile(own_id):
        shutil.copy2(own_id, os.path.join(there, "device_id"))
    store.update(there, token=answer["token"], license_id=answer["license_id"], server=client.server_url())
    store.touch_clock(there)
    store.save_key(there, key, _slot(found["id"]))
    _write({**data, "clients": listed})
    return found


def remove(client_id: str) -> None:
    """Take a client off this computer: their access, saved key, settings and history. Finished files stay.
    Raises OSError, and keeps the client on the list, if their folder cannot be deleted."""
    import app_meta
    import licensing
    from licensing import client, secretstore, store
    found = next((c for c in clients() if c["id"] == client_id), None)
    if found is None:
        return
    home = _home(client_id)
    try:
        client.deactivate(found["license_id"], licensing.device_fingerprint(), app_version=app_meta.VERSION,
                          token=store.load(os.path.join(home, ".prism")).get("token") or "")
    except (licensing.ServerError, licensing.Unreachable):
        pass                                # the console still shows them, and can stop the intern
    if os.path.isdir(home):
        shutil.rmtree(home)
    secretstore.forget_key(_slot(client_id))
    _write({**_read(), "clients": [c for c in clients() if c["id"] != client_id]})


def relaunch(client_id: str = "") -> None:
    """Start Prism as `client_id`, or on the client screen. The caller closes this one."""
    global leaving
    import apply_update
    import updater
    apply_update.spawn_detached(updater.relaunch_argv() + (["--client", client_id] if client_id else []))
    leaving = True

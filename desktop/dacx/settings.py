"""Where Dacx keeps its settings and which port it listens on, and the
one-time move out of Store Python's private folder (Dacx plan, F7).

Two settings for development, so a second Dacx can run beside the one in the
tray: DACX_HOME (a settings folder of its own) and DACX_PORT.
"""
import glob
import os
import shutil

DEFAULT_PORT = 9876


def user_data(env=os.environ) -> str:
    return env.get("DACX_HOME") or os.path.join(env.get("APPDATA", os.path.expanduser("~")), "Dacx")


def port(env=os.environ) -> int:
    try:
        p = int(env.get("DACX_PORT", DEFAULT_PORT))
    except ValueError:
        return DEFAULT_PORT
    return p if 0 < p < 65536 else DEFAULT_PORT


def adopt_store_python(user_data: str, local_appdata: str = None):
    """Python from the Microsoft Store keeps whatever Dacx writes to %APPDATA%
    in a private folder of its own. Dacx.exe reads the real %APPDATA%, so on
    its first start it copies that folder over once, and the paired phones,
    the deck and the Spotify link come with it. Returns the folder it copied
    from, or None when there was nothing to do.

    Under Store Python itself the real path already "exists" (Windows shows
    it the private folder there), so this never copies a folder onto itself."""
    if os.path.exists(user_data):
        return None
    local = local_appdata or os.environ.get("LOCALAPPDATA")
    if not local:
        return None
    pattern = os.path.join(local, "Packages", "PythonSoftwareFoundation.Python.*",
                           "LocalCache", "Roaming", "Dacx")
    found = [d for d in glob.glob(pattern) if os.path.isdir(d) and os.listdir(d)]
    if not found:
        return None
    source = max(found, key=os.path.getmtime)     # the Python used last
    shutil.copytree(source, user_data)
    return source

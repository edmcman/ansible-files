import configparser
from pathlib import Path
import subprocess
import sys


def read_profiles(registry):
    profiles = configparser.ConfigParser(interpolation=None)
    profiles.read(registry)
    return [profiles[name] for name in profiles if name.startswith("Profile")]


def default_profile(registry):
    profiles = read_profiles(registry)
    if not profiles:
        subprocess.run(
            ["flatpak", "run", "org.zotero.Zotero", "-headless", "-CreateProfile", "default"],
            check=True,
        )
        profiles = read_profiles(registry)
    profile = next((item for item in profiles if item.getboolean("Default", False)), profiles[0])
    path = Path(profile["Path"])
    return registry.parent / path if profile.getboolean("IsRelative") else path


def trust_certificate(profile, certificate):
    name = "Zscaler Root CA"
    command = ["certutil", "-d", f"sql:{profile}"]
    if (profile / "cert9.db").exists():
        entries = subprocess.check_output([*command, "-L"], text=True)
        for line in entries.splitlines():
            fields = line.rsplit(None, 1)
            if len(fields) == 2 and fields[0] == name:
                stored = subprocess.check_output([*command, "-L", "-r", "-n", name])
                expected = subprocess.check_output(
                    ["openssl", "x509", "-in", str(certificate), "-outform", "DER"]
                )
                if stored == expected and "C" in fields[1].split(",")[0]:
                    return

    subprocess.run(
        [*command, "-A", "-n", name, "-t", "C,,", "-i", str(certificate)],
        stdin=subprocess.DEVNULL,
        check=True,
    )
    print(f"Imported {name}")


certificate = Path(sys.argv[1])
subprocess.run(["openssl", "verify", str(certificate)], check=True)
trust_certificate(default_profile(Path.home() / ".zotero/zotero/profiles.ini"), certificate)

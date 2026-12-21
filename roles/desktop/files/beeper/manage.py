#!/usr/bin/env python3
import configparser
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

URL = 'https://api.beeper.com/desktop/download/linux/x64/stable/com.automattic.beeper.desktop'
GEAR = ['flatpak', 'run', 'it.mijorus.gearlever']
HOME = Path.home()


def gear(*args):
    result = subprocess.run(GEAR + list(args), text=True, capture_output=True)
    if result.stderr:
        print(result.stderr, file=sys.stderr, end='')
    result.check_returncode()
    if args[0] == '--list-updates' and ('ERROR' in result.stderr or 'Traceback' in result.stderr):
        raise RuntimeError('Gear Lever failed to check for updates')
    return result.stdout


def apps(kind):
    data = json.loads(gear(f'--list-{kind}', '--json'))
    if data['schema_version'] != 1:
        raise ValueError('Unsupported Gear Lever JSON schema')
    apps = [app for app in data[kind]
            if app['name'].casefold() in ('beeper', f"beeper ({app['current_version']})".casefold())]
    directory = HOME / '.local/share/applications'
    ids = {app['desktop_id'] for app in apps}
    return [app for app in apps if not ((directory / app['desktop_id']).is_symlink()
            and (directory / app['desktop_id']).resolve().name in ids)]


def beeper():
    matches = apps('installed')
    if len(matches) != 1:
        raise ValueError(f'Expected one integrated Beeper, found {len(matches)}')
    return matches[0]


def running(app):
    if app['running'] is not False:
        return True
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():
            continue
        try:
            if f"APPIMAGE={app['path']}".encode() in (proc / 'environ').read_bytes().split(b'\0'):
                return True
        except (PermissionError, ProcessLookupError, FileNotFoundError):
            pass
    return False


def autostart(app):
    desktop = app['desktop_id']
    if not desktop or Path(desktop).name != desktop:
        raise ValueError('Beeper has no valid desktop ID')
    source = HOME / '.local/share/applications' / desktop
    if not source.is_file():
        raise FileNotFoundError(source)
    target = HOME / '.config/autostart/beeper.desktop'
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_symlink() and os.readlink(target) == str(source):
        return False
    target.unlink(missing_ok=True)
    target.symlink_to(source)
    return True


def migrate_launchers(app, previous=None):
    directory = HOME / '.local/share/applications'
    source = directory / app['desktop_id']
    changed = False
    for name in ('Beeper.desktop', 'beeper.desktop'):
        target = directory / name
        if target == source:
            continue
        content = f'[Desktop Entry]\nType=Application\nName=Beeper\nExec=gtk-launch {app["desktop_id"]} %u\nNoDisplay=true\nX-Beeper-Managed-Launcher=true\n'
        if target.is_file() and not target.is_symlink() and target.read_text() == content:
            continue
        if not (target.is_symlink() and os.readlink(target) in
                {str(source), str(directory / (previous or app['desktop_id']))}):
            existing = target if target.exists() else Path('/usr/share/applications') / name
            if not existing.exists():
                continue
            config = configparser.ConfigParser(interpolation=None, strict=False)
            config.read(existing)
            if (config.get('Desktop Entry', 'Exec', fallback='').split()[:1] != ['/usr/local/bin/beeper']
                    and not config.getboolean('Desktop Entry', 'X-Beeper-Managed-Launcher', fallback=False)):
                continue
        if target.exists() and not target.is_symlink() and not target.read_text().startswith('[Desktop Entry]\nType=Application\nName=Beeper\nExec=gtk-launch '):
            backup = target.with_suffix(target.suffix + '.legacy')
            if not backup.exists():
                shutil.copy2(target, backup)
        target.unlink(missing_ok=True)
        target.write_text(content)
        changed = True
    return changed


def disable_builtin_updates():
    # Gear Lever owns updates; Beeper's own updater replaces the AppImage behind it.
    path = HOME / '.config/BeeperTexts/config.json'
    config = json.loads(path.read_text()) if path.exists() else {}
    if config.get('auto_update_disabled') is True:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**config, 'auto_update_disabled': True}, indent=2))
    return True


def setup():
    matches = apps('installed')
    changed = False
    if not matches:
        with tempfile.TemporaryDirectory(dir=HOME) as tmp:
            image = Path(tmp) / 'Beeper.AppImage'
            request = urllib.request.Request(URL, headers={'User-Agent': 'beeper-manage/1.0'})
            with urllib.request.urlopen(request) as response, image.open('wb') as dest:
                shutil.copyfileobj(response, dest)
            gear('--integrate', str(image), '-y')
        changed = True
    app = beeper()
    config = configparser.ConfigParser(interpolation=None)
    config.read(HOME / '.var/app/it.mijorus.gearlever/config/gearlever.conf')
    section = 'app.' + hashlib.md5(app['path'].encode()).hexdigest() + '.update_manager'
    if (config.get(section, 'manager', fallback=None), config.get(section, 'url', fallback=None)) != ('StaticFileUpdater', URL):
        gear('--set-update-source', app['path'], '--manager', 'StaticFileUpdater', f'url={URL}')
        changed = True
    changed = autostart(app) or changed
    changed = migrate_launchers(app) or changed
    changed = disable_builtin_updates() or changed
    print('changed' if changed else 'unchanged')


def update():
    # Reapplied because a running Beeper persisting its preferences writes back the config it loaded at launch.
    disable_builtin_updates()
    app = beeper()
    updates = apps('updates')
    if len(updates) > 1 or (updates and updates[0]['path'] != app['path']):
        raise ValueError('Ambiguous Beeper update')
    marker = HOME / '.cache/beeper-update-notified'
    if updates:
        was_running = running(app)
        if was_running:
            if not marker.exists():
                subprocess.run(['notify-send', 'Beeper update available',
                                'Quit Beeper to install the update.'], check=True)
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.touch()
            print('Beeper is running; waiting for it to exit', flush=True)
            while running(beeper()):
                time.sleep(10)
        print(gear('--update', app['path'], '-y'), end='')
        updated = beeper()
        autostart(updated)
        migrate_launchers(updated, app['desktop_id'])
        print('Beeper updated')
        if was_running:
            # A separate scope keeps Beeper alive after this oneshot service's cgroup is torn down.
            subprocess.run(['systemd-run', '--user', '--scope', '--collect', '--quiet',
                            'gtk-launch', updated['desktop_id']], check=True)
    else:
        print('Beeper is up to date')
    marker.unlink(missing_ok=True)


if __name__ == '__main__':
    {'setup': setup, 'update': update}[sys.argv[1]]()

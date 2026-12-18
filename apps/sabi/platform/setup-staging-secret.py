#!/usr/bin/env python3
"""Interactive operator tool; never writes a credential file or prints Secret data."""
import argparse
import base64
import getpass
import json
import os
import re
import resource
import secrets
import stat
import subprocess
import sys
import warnings
from pathlib import Path


NAMESPACE = 'platform'
NAME = 'sabi-staging'
PASSWORD_KEYS = tuple(f'ALPHA_{role}_PASSWORD' for role in
                      ('DB_ADMIN', 'APP', 'MIGRATOR', 'INVITATION', 'CLASSROOM', 'PUSH')) + ('REDIS_PASSWORD',)
KEY = 'RESEND_DELIVERY_ENCRYPTION_KEY'
EMAIL = r'[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+'


class SetupError(Exception):
    """An error safe to print without leaking input values."""


def checked(value, key, pattern):
    if not re.fullmatch(pattern, value):
        raise SetupError(f'{key} is missing or has an invalid format')
    return value


def kubectl(context, *args, payload=None):
    result = subprocess.run(
        ['kubectl', '--context', context, '--namespace', NAMESPACE, '--request-timeout=15s', *args],
        input=payload, capture_output=True, text=True, check=False,
    )
    if result.returncode:
        # An API error can echo invalid request data. Do not forward either stream.
        raise SetupError(f'kubectl {args[0]} failed; check context, access, admission or concurrent changes')
    return result.stdout


def hidden(label, default=None):
    suffix = ' (Enter keeps existing)' if default is not None else ''
    value = getpass.getpass(f'{label}{suffix}: ')
    return default if value == '' and default is not None else value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--context', required=True, help='Explicit staging Kubernetes context')
    args = parser.parse_args()
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise SetupError('An unredirected interactive terminal is required')
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    warnings.simplefilter('error', getpass.GetPassWarning)

    raw = kubectl(args.context, 'get', 'secret', NAME, '--ignore-not-found', '-o', 'json')
    existing = json.loads(raw) if raw.strip() else None
    if existing and (existing.get('type') != 'Opaque' or existing.get('immutable') or
                     existing['metadata'].get('ownerReferences') or not existing['metadata'].get('resourceVersion')):
        raise SetupError('Existing Secret is not unmanaged mutable Opaque or has no resourceVersion; no change made')
    old = existing.get('data', {}) if existing else {}

    def previous(key):
        if key not in old:
            return None
        try:
            return base64.b64decode(old[key], validate=True).decode()
        except (ValueError, UnicodeError):
            raise SetupError(f'Existing {key} has invalid encoding') from None

    data = {}
    for key in (*PASSWORD_KEYS, KEY):
        if existing and key not in old:
            raise SetupError(f'Existing Secret is missing {key}; repair separately to avoid an unsafe rotation')
        value = previous(key) if existing else (base64.b64encode(secrets.token_bytes(32)).decode() if key == KEY else secrets.token_hex(24))
        data[key] = checked(value, key, r'[A-Za-z0-9+/]{43}=' if key == KEY else r'[a-fA-F0-9]{48}')
        if key == KEY and base64.b64encode(base64.b64decode(value)).decode() != value:
            raise SetupError(f'{KEY} must be canonical base64')

    print(f'Target: {args.context} / {NAMESPACE} / {NAME}', file=sys.stderr)
    print('Use staging-only provider credentials and a dedicated GHCR login with read:packages only.', file=sys.stderr)
    gh_user = checked(hidden('GHCR username'), 'GHCR username', r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})(?:\[bot\])?')
    gh_token = checked(hidden('GHCR read-only token'), 'GHCR token', r'[A-Za-z0-9_\-]{20,}')
    auth = base64.b64encode(f'{gh_user}:{gh_token}'.encode()).decode()
    data['SABI_GHCR_CONFIG'] = json.dumps({'auths': {'ghcr.io': {'auth': auth}}}, separators=(',', ':'))

    for key, pattern in [('FB_PROJECT_ID', r'[a-z][a-z0-9-]{4,28}[a-z0-9]'),
                         ('FB_CLIENT_EMAIL', EMAIL), ('RESEND_FROM_EMAIL', EMAIL),
                         ('RESEND_API_KEY', r'[^\s\x00-\x1f\x7f]{8,}'),
                         ('EXPO_PUSH_ACCESS_TOKEN', r'[^\s\x00-\x1f\x7f]*')]:
        label = key + (' (optional unless Expo push security is enabled; type NONE to clear)' if key == 'EXPO_PUSH_ACCESS_TOKEN' else '')
        value = hidden(label, previous(key))
        data[key] = checked('' if key == 'EXPO_PUSH_ACCESS_TOKEN' and value == 'NONE' else value, key, pattern)
    if data['FB_PROJECT_ID'].startswith('demo-') or not data['FB_CLIENT_EMAIL'].endswith('.gserviceaccount.com'):
        raise SetupError('Use a real staging Firebase project and its service account')

    old_private_key = previous('FB_PRIVATE_KEY')
    path = hidden('Path to protected Firebase service-account JSON', '' if old_private_key else None)
    if path:
        try:
            fd = os.open(Path(path).expanduser(), os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
            with os.fdopen(fd) as source:
                info = os.fstat(source.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.getuid():
                    raise ValueError()
                account = json.load(source)
            if (account.get('type'), account.get('project_id'), account.get('client_email')) != (
                    'service_account', data['FB_PROJECT_ID'], data['FB_CLIENT_EMAIL']):
                raise ValueError()
            private_key = account.get('private_key', '')
        except (OSError, ValueError, AttributeError):
            raise SetupError('Firebase JSON must be a private, owner-only file matching the project and email') from None
    elif old_private_key and data['FB_PROJECT_ID'] == previous('FB_PROJECT_ID') and data['FB_CLIENT_EMAIL'] == previous('FB_CLIENT_EMAIL'):
        private_key = old_private_key.replace(r'\n', '\n')
    else:
        raise SetupError('A matching Firebase service-account file is required')
    data['FB_PRIVATE_KEY'] = checked(private_key, 'FB_PRIVATE_KEY',
                                    r'-----BEGIN PRIVATE KEY-----\n[A-Za-z0-9+/=\n]+\n-----END PRIVATE KEY-----\n?')

    verb = 'replace' if existing else 'create'
    expected = f'{verb} {args.context} {NAMESPACE}/{NAME}'
    if input(f'Type exactly "{expected}" to approve: ') != expected:
        print('Cancelled. No change made.')
        return
    manifest = existing or {'apiVersion': 'v1', 'kind': 'Secret', 'type': 'Opaque',
                            'metadata': {'namespace': NAMESPACE, 'name': NAME}}
    manifest['metadata'].pop('managedFields', None)
    manifest['metadata'].get('annotations', {}).pop('kubectl.kubernetes.io/last-applied-configuration', None)
    manifest['data'] = {**old, **{k: base64.b64encode(v.encode()).decode() for k, v in data.items()}}
    # replace keeps resourceVersion: a concurrent writer causes failure, not a lost update.
    kubectl(args.context, verb, '-f', '-', payload=json.dumps(manifest))
    print(f'{NAMESPACE}/{NAME}: {verb} succeeded; no values displayed.')


if __name__ == '__main__':
    try:
        main()
    except (SetupError, ValueError, OSError, EOFError, KeyboardInterrupt, getpass.GetPassWarning) as error:
        print(str(error) if isinstance(error, SetupError) else 'Setup stopped; no credential details displayed.', file=sys.stderr)
        sys.exit(1)
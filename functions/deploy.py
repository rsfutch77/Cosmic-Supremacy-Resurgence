"""
deploy.py: the only deploy this directory is allowed to do

    python functions/deploy.py --check          say what would run
    python functions/deploy.py                  test, then deploy
    python functions/deploy.py --skip-tests     deploy untested, for an outage

Every deploy first runs `predeploy_tests.py` against the Local Emulator Suite
and refuses to deploy if a suite fails (Operations Checklist FB-GBPF-1).
`--skip-tests` is for a relay already down, when a fix cannot wait for the
suites; say so in the incident review.

Every deploy, `--skip-tests` included, also reads the project's IAM policy and
refuses if `cs-relay` lacks a project role in `RELAY_ROLES`. The emulators
enforce no IAM, so a missing role passes every suite and fails only live.

    firebase deploy --only functions:relay --project cs-resurgence

`cs-resurgence` also serves the live website from `site/`. A `firebase deploy`
without `--only`, from a directory whose `firebase.json` has a `hosting` block,
replaces that website. This directory's `firebase.json` must have no `hosting`
key, and this script refuses any deploy not scoped to `--only functions`.

The predeploy step runs `bundle.py`, which rebuilds `cs_store/` from `server/`.

A first deploy needs the IAM Credentials API to sign Cloud Storage URLs, since
the runtime service account has no private key. Once, by the operator:

    gcloud services enable iamcredentials.googleapis.com --project cs-resurgence
    SA=<runtime-sa>@cs-resurgence.iam.gserviceaccount.com
    gcloud iam service-accounts add-iam-policy-binding $SA \\
        --member=serviceAccount:$SA \\
        --role=roles/iam.serviceAccountTokenCreator \\
        --project cs-resurgence

The runtime account is the one the deploy reports, granted the role on itself.
Without it every signed URL raises about a missing private key.

Sent logs and the daily log counts are deleted by Firestore TTL policies on
their `expire_at` field. Once, by the operator:

    gcloud firestore fields ttls update expire_at \\
        --collection-group=beta_logs --enable-ttl --project cs-resurgence
    gcloud firestore fields ttls update expire_at \\
        --collection-group=beta_log_quota --enable-ttl --project cs-resurgence

`gcloud firestore fields ttls list --project cs-resurgence` shows them.
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

PROJECT = 'cs-resurgence'
COMMAND = ['firebase', 'deploy', '--only', 'functions:relay',
           '--project', PROJECT]
RELAY_ACCOUNT = 'serviceAccount:cs-relay@cs-resurgence.iam.gserviceaccount.com'
# Project-level roles only; the bucket and self roles in main.py are not read.
RELAY_ROLES = (
    'roles/datastore.user',
    'roles/serviceusage.serviceUsageConsumer',
    'roles/firebaseauth.viewer',     # reads a user to refuse a revoked sign-in
)


def refuse_unless_scoped(command) -> None:
    """A deploy that does not name one function does not run from here."""
    if 'deploy' in command and '--only' not in command:
        raise SystemExit('refused: a deploy from this directory must be '
                         '--only functions:relay, because this project serves '
                         'the live website')
    for i, word in enumerate(command):
        if word == '--only' and not command[i + 1].startswith('functions'):
            raise SystemExit(f'refused: --only {command[i + 1]} is not '
                             f'functions')


def missing_roles(policy: dict, member: str = RELAY_ACCOUNT,
                  needed=RELAY_ROLES) -> list:
    """The roles in `needed` that `member` holds unconditionally nowhere."""
    held = {b.get('role') for b in policy.get('bindings', [])
            if member in b.get('members', []) and not b.get('condition')}
    return [r for r in needed if r not in held]


def read_policy(project: str = PROJECT) -> dict:
    """The project's IAM policy, read with gcloud."""
    import json
    import shutil
    exe = shutil.which('gcloud')
    if exe is None:
        raise SystemExit('refused: gcloud is not on PATH, so the relay\'s '
                         'roles cannot be checked')
    got = subprocess.run([exe, 'projects', 'get-iam-policy', project,
                          '--format=json'], capture_output=True, text=True)
    if got.returncode != 0:
        raise SystemExit(f'refused: the IAM policy could not be read '
                         f'({got.stderr.strip()[:200]})')
    return json.loads(got.stdout)


def refuse_unless_roles(policy: dict) -> None:
    """A relay whose account lacks a role it needs is not deployed."""
    missing = missing_roles(policy)
    if missing:
        raise SystemExit(f'refused: cs-relay lacks {", ".join(missing)}, so '
                         f'the live relay would refuse requests the emulators '
                         f'accept')


def run_suites() -> int:
    """`predeploy_tests.py` under freshly started emulators."""
    script = f'"{sys.executable}" "{os.path.join(HERE, "predeploy_tests.py")}"'
    return subprocess.call([sys.executable, os.path.join(HERE, 'emulators.py'),
                            '--exec', script], cwd=HERE)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    ap.add_argument('--check', action='store_true',
                    help='print the command and the config, and run nothing')
    ap.add_argument('--skip-tests', action='store_true',
                    help='deploy without the emulator suites first')
    a = ap.parse_args()
    refuse_unless_scoped(COMMAND)
    print(' '.join(COMMAND))
    print(f'  from {HERE}')
    if a.check:
        import json
        with open(os.path.join(HERE, 'firebase.json'), encoding='utf-8') as f:
            config = json.load(f)
        print(f'  firebase.json keys: {sorted(config)}')
        if 'hosting' in config:
            raise SystemExit('refused: this firebase.json has a hosting key')
        print('  no hosting key, so this config cannot deploy the website')
        return 0
    refuse_unless_roles(read_policy())
    print(f'  cs-relay holds {", ".join(RELAY_ROLES)}')
    if a.skip_tests:
        print('  the emulator suites are skipped')
    elif run_suites() != 0:
        raise SystemExit('refused: a suite failed, so nothing was deployed')
    # On Windows the CLI is `firebase.cmd`, which `CreateProcess` does not find
    # from the bare name, so the executable is resolved first.
    import shutil
    exe = shutil.which(COMMAND[0])
    if exe is None:
        raise SystemExit(f'{COMMAND[0]} is not on PATH')
    return subprocess.call([exe] + COMMAND[1:], cwd=HERE)


if __name__ == '__main__':
    sys.exit(main())

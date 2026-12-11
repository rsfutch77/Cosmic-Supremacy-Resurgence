"""
test_relay_roles.py: a relay deploy refuses when cs-relay lacks a role
=====================================================================
    server\\.venv\\Scripts\\python.exe server\\tests\\test_relay_roles.py

The emulators enforce no IAM, so `deploy.py` reads the live policy and checks
`cs-relay`'s project roles itself. These checks feed it policies by hand; no
emulator, network or gcloud is needed.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'functions'))

import deploy  # noqa: E402

PASS, FAIL = [], []


def check(label, got, want):
    ok = got == want
    (PASS if ok else FAIL).append(label)
    print(f'  {"ok  " if ok else "FAIL"}  {label}' + ('' if ok else f'\n        got  {got!r}\n        want {want!r}'))


def policy(*pairs):
    return {'bindings': [{'role': r, 'members': list(m)} for r, m in pairs]}


def refused(p):
    try:
        deploy.refuse_unless_roles(p)
    except SystemExit as exc:
        return str(exc)
    return None


ME = deploy.RELAY_ACCOUNT
OTHER = 'serviceAccount:cs-referee@cs-resurgence.iam.gserviceaccount.com'
FULL = policy(*[(r, [ME]) for r in deploy.RELAY_ROLES])


def main():
    print('roles the relay needs')
    check('the Auth viewer role is one of them',
          'roles/firebaseauth.viewer' in deploy.RELAY_ROLES, True)
    check('every role held: nothing missing', deploy.missing_roles(FULL), [])
    check('every role held: the deploy goes on', refused(FULL), None)

    print('a role missing')
    no_auth = policy(('roles/datastore.user', [ME]),
                     ('roles/serviceusage.serviceUsageConsumer', [ME]))
    check('the Auth viewer role is named', deploy.missing_roles(no_auth),
          ['roles/firebaseauth.viewer'])
    msg = refused(no_auth) or ''
    check('the deploy is refused, naming the role',
          msg.startswith('refused:') and 'roles/firebaseauth.viewer' in msg, True)
    check('an empty policy is missing all of them',
          deploy.missing_roles({}), list(deploy.RELAY_ROLES))

    print('a role held by someone else does not count')
    elsewhere = policy(*[(r, [OTHER]) for r in deploy.RELAY_ROLES])
    check('another account holding the roles', deploy.missing_roles(elsewhere),
          list(deploy.RELAY_ROLES))

    print('a conditional grant does not count')
    cond = {'bindings': [{'role': r, 'members': [ME]} for r in deploy.RELAY_ROLES]}
    cond['bindings'][2]['condition'] = {'title': 'until Friday',
                                        'expression': 'request.time < timestamp("2026-12-12T00:00:00Z")'}
    check('the conditional role is named', deploy.missing_roles(cond),
          [deploy.RELAY_ROLES[2]])

    print(f'\n{len(PASS)} passed, {len(FAIL)} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())

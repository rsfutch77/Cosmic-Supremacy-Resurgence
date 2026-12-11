"""
predeploy_tests.py: the suites a relay deploy must pass first
    python functions/emulators.py --exec "python functions/predeploy_tests.py"

Runs every server test that exercises the relay or the stores, against the
emulators that `emulators.py --exec` started, and exits 1 if any fails.
`deploy.py` runs it before every deploy (Operations Checklist FB-GBPF-1).
None of these start or stop the game client.
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.join(os.path.dirname(HERE), 'server', 'tests')

SUITES = (
    'test_relay_function', 'test_relay_health', 'test_relay_costs',
    'test_relay_arms', 'test_png_clean', 'test_turn_analytics',
    'test_store_equivalence',
    'test_submission_path', 'test_join_seat', 'test_seat_rebind',
    'test_penalty_tool', 'test_message_blocks', 'test_galaxy_directory',
    'test_galaxy_close', 'test_galaxy_tool', 'test_public_listing',
    'test_end_vote', 'test_data_request', 'test_log_upload', 'test_replay',
    'test_relay_roles',
)
EMULATOR_VARS = ('FIRESTORE_EMULATOR_HOST', 'STORAGE_EMULATOR_HOST',
                 'FIREBASE_AUTH_EMULATOR_HOST')


def main() -> int:
    missing = [v for v in EMULATOR_VARS if not os.environ.get(v)]
    if missing:
        print(f'refused: {", ".join(missing)} not set; run this under '
              f'`emulators.py --exec`, or the suites skip and prove nothing')
        return 1
    failed = []
    for name in SUITES:
        start = time.time()
        got = subprocess.run([sys.executable, os.path.join(TESTS, name + '.py')],
                             capture_output=True, text=True,
                             encoding='utf-8', errors='replace')
        took = time.time() - start
        last = (got.stdout.strip().splitlines() or [''])[-1]
        if got.returncode != 0 or 'SKIPPED' in got.stdout:
            failed.append(name)
            print(f'  FAIL  {name} ({took:.0f}s)', flush=True)
            print('\n'.join('        ' + line for line in
                            (got.stdout + got.stderr).strip().splitlines()[-15:]))
        else:
            print(f'  ok    {name} ({took:.0f}s) {last}', flush=True)
    print(f'\n{len(SUITES) - len(failed)} of {len(SUITES)} suites passed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())

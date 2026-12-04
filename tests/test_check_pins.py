import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('check_pins', ROOT / '.github/workflows/scripts/check-pins.py')
check_pins = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check_pins)

A, B = 'a' * 40, 'b' * 40


class CheckPinsTests(unittest.TestCase):
    def test_committed_pin_files_are_well_formed(self):
        for name in ('stable.env', 'nightly.env'):
            with self.subTest(file=name):
                pins, errors = check_pins.parse((ROOT / name).read_text())
                self.assertEqual(errors, [])
                self.assertTrue(pins)

    def test_assignment_format(self):
        good = (f'# comment\n\nSRCREV_lsc="{A}" # v1.2.3\nSRCREV_ums_service=""\n'
                f'LAYER_VERSION_meta_librescoot="wrynose"\nLAYER_VERSION_meta_mender="{B}"\n'
                'DISTRO_CODENAME="wrynose"\n')
        pins, errors = check_pins.parse(good)
        self.assertEqual(errors, [])
        self.assertEqual(pins[0], (3, 'SRCREV_lsc', A, 'v1.2.3'))
        self.assertEqual(len(pins), 5)
        for line in [f'SRCREV_lsc="{A[:12]}"', 'SRCREV_lsc="main"', f'SRCREV_lsc="{A.upper()}"',
                     f'SRCREV_lsc={A}', f'SRCREV_lsc="{A}', f'SRCREV_lsc = "{A}"',
                     'LAYER_VERSION_meta_mender="two words"', 'echo oops']:
            with self.subTest(line=line):
                self.assertEqual(len(check_pins.parse(line + '\n')[1]), 1)

    def test_repository_names(self):
        for name, repo in [('SRCREV_dbc_backlight_service', 'librescoot/dbc-backlight-service'),
                           ('SRCREV_radio_gaga', 'rescoot/radio-gaga'),
                           ('SRCREV_linux_imx_led', 'librescoot/kernel-module-imx-pwm-led'),
                           ('LAYER_VERSION_meta_librescoot', 'librescoot/meta-librescoot'),
                           ('LAYER_VERSION_meta_mender', None), ('DISTRO_CODENAME', None)]:
            self.assertEqual(check_pins.repository(name), repo)

    def test_release_tag_comments_must_match_the_tag(self):
        tags = {('librescoot/lsc', 'v1.2.3'): A, ('librescoot/meta-librescoot', 'v2.0.0'): B}
        asked = []

        def resolve(repo, tag):
            asked.append((repo, tag))
            return tags.get((repo, tag))

        pins = [(1, 'SRCREV_lsc', A, 'v1.2.3'),
                (2, 'LAYER_VERSION_meta_librescoot', B, 'v2.0.0'),
                (3, 'SRCREV_connect_service', A, 'v0.2.2-1-g6f56daa'),
                (4, 'SRCREV_ums_service', A, ''),
                (5, 'LAYER_VERSION_meta_librescoot', 'wrynose', 'v2.0.0'),
                (6, 'LAYER_VERSION_meta_mender', A, 'v1.0.0')]
        self.assertEqual(check_pins.tag_errors(pins, resolve), [])
        self.assertEqual(asked, [('librescoot/lsc', 'v1.2.3'), ('librescoot/meta-librescoot', 'v2.0.0')])
        wrong = check_pins.tag_errors([(1, 'SRCREV_lsc', B, 'v1.2.3')], resolve)
        self.assertEqual(wrong, [f'1: SRCREV_lsc is commented v1.2.3, but librescoot/lsc v1.2.3 is {A}'])
        missing = check_pins.tag_errors([(7, 'SRCREV_lsc', A, 'v9.9.9')], resolve)
        self.assertEqual(missing, ['7: SRCREV_lsc is commented v9.9.9, which is not a tag in librescoot/lsc'])


if __name__ == '__main__':
    unittest.main()

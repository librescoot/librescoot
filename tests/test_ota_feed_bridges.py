import copy
import importlib.util
import io
import os
import tempfile
from pathlib import Path
import unittest
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / '.github/workflows/scripts/verify-ota-feed-bridges.py'
spec = importlib.util.spec_from_file_location('verify_ota_feed_bridges', SCRIPT)
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)
TAGS = {'stable': 'v1.4.3', 'testing': 'testing-20261115T100000', 'nightly': 'nightly-20261115T100000'}


def item(tag):
    return {'tag_name': tag, 'assets': [{'name': f'librescoot-unu-{board}-{tag}.mender', 'sha256': 'a' * 64}
                                        for board in ('mdb', 'dbc')]}


class FeedBridgeGuardTest(unittest.TestCase):
    def setUp(self):
        self.legacy = {channel: item(tag) for channel, tag in TAGS.items()}
        self.bridge = {'version': 1, 'bridges': copy.deepcopy(self.legacy)}
        self.v2 = {channel: {'tag_name': f'future-{channel}'} for channel in TAGS}

    def test_matching_live_indexes_pass(self):
        self.assertEqual(verify.verify(self.legacy, self.v2, self.bridge, 'testing-20261116T100000'), TAGS)

    def test_never_recompress_any_bridge(self):
        for tag in TAGS.values():
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                verify.verify(self.legacy, self.v2, self.bridge, tag)

    def test_unpinned_missing_or_inconsistent_feeds_fail_closed(self):
        cases = []
        old = copy.deepcopy(self.legacy); old['stable']['tag_name'] = 'v1.4.4'; cases.append((old, self.v2, self.bridge))
        missing = copy.deepcopy(self.v2); missing.pop('testing'); cases.append((self.legacy, missing, self.bridge))
        broken = copy.deepcopy(self.bridge); broken['bridges']['nightly']['assets'].pop(); cases.append((self.legacy, self.v2, broken))
        for args in cases:
            with self.subTest(args=args), self.assertRaises(ValueError):
                verify.verify(*args, 'nightly-20261116T100000')


ANCHORS = {'stable': 'v1.5.0', 'testing': 'testing-20261203T100000', 'nightly': 'nightly-20261202T124610'}


class CapabilityAnchorTest(unittest.TestCase):
    def setUp(self):
        self.bridge = {'version': 1, 'bridges': {c: item(t) for c, t in TAGS.items()},
                       'capability_anchors': {'nightly': item(ANCHORS['nightly'])}}

    def test_anchored_channel_recompresses(self):
        self.assertEqual(verify.capability_anchor(self.bridge, 'nightly-20261203T010000'),
                         (ANCHORS['nightly'], None))
        self.bridge['capability_anchors']['stable'] = item(ANCHORS['stable'])
        self.assertEqual(verify.capability_anchor(self.bridge, 'v1.5.1'), (ANCHORS['stable'], None))

    def test_unanchored_channel_stays_gzip(self):
        cases = {'v1.5.1': 'stable has no', 'testing-20261204T100000': 'testing has no',
                 'custom-nightly-20261203T010000-feature': 'not published'}
        for tag, reason in cases.items():
            with self.subTest(tag=tag):
                anchor, why = verify.capability_anchor(self.bridge, tag)
                self.assertIsNone(anchor)
                self.assertIn(reason, why)
        del self.bridge['capability_anchors']
        self.assertIsNone(verify.capability_anchor(self.bridge, 'nightly-20261203T010000')[0])

    def test_anchor_itself_stays_gzip(self):
        anchor, why = verify.capability_anchor(self.bridge, ANCHORS['nightly'])
        self.assertIsNone(anchor)
        self.assertIn('must remain gzip', why)

    def test_malformed_anchor_record_fails(self):
        cases = []
        x = copy.deepcopy(self.bridge); x['capability_anchors'] = []; cases.append(x)
        x = copy.deepcopy(self.bridge); x['capability_anchors']['nightly']['tag_name'] = 'testing-20261203T100000'; cases.append(x)
        x = copy.deepcopy(self.bridge); x['capability_anchors']['nightly']['assets'].pop(); cases.append(x)
        x = copy.deepcopy(self.bridge); x['capability_anchors']['nightly'] = 'nightly-20261202T124610'; cases.append(x)
        for bridge in cases:
            with self.subTest(bridge=bridge), self.assertRaises(ValueError):
                verify.capability_anchor(bridge, 'nightly-20261203T010000')

    def run_main(self, tag):
        documents = {'latest.json': {c: item(t) for c, t in TAGS.items()},
                     'v2/latest.json': {c: {'tag_name': f'future-{c}'} for c in TAGS},
                     'v2/bridge.json': self.bridge}
        with tempfile.TemporaryDirectory() as root:
            output = os.path.join(root, 'output')
            with mock.patch.object(verify, 'fetch', lambda path: copy.deepcopy(documents[path])), \
                    mock.patch.dict(os.environ, {'CURRENT_TAG': tag, 'GITHUB_OUTPUT': output}), \
                    mock.patch('sys.stdout', new_callable=io.StringIO) as stdout:
                verify.main()
            with open(output) as f:
                return f.read(), stdout.getvalue()

    def test_main_reports_decision_through_step_output(self):
        decision, log = self.run_main('nightly-20261203T010000')
        self.assertEqual(decision, 'zstd=true\n')
        decision, log = self.run_main('testing-20261204T100000')
        self.assertEqual(decision, 'zstd=false\n')
        self.assertIn('testing has no published capability anchor', log)

    def test_main_still_fails_without_bridges(self):
        del self.bridge['bridges']['nightly']
        with self.assertRaises(ValueError):
            self.run_main('nightly-20261203T010000')


if __name__ == '__main__':
    unittest.main()

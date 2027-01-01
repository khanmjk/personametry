import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import check_live


class PublishCheck(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / 'data').mkdir()
        for name in ['index.html', 'data/timeentries_harvest.json', 'data/timeentries.json', 'data/blog.json']:
            (self.root / name).write_bytes(name.encode())
        check_live.manifest(self.root, 'abc')
        digest = hashlib.sha256((self.root / 'release.json').read_bytes()).hexdigest()
        for strategy in (patch.dict(os.environ, EXPECTED_MANIFEST=digest),
                         patch.object(check_live, 'fetch', lambda path, rev: (self.root / path).read_bytes()),
                         patch.object(check_live.time, 'sleep'), patch('builtins.print')):
            strategy.start()
            self.addCleanup(strategy.stop)

    def test_matching_release(self):
        check_live.verify('abc')

    def test_wrong_revision(self):
        with self.assertRaisesRegex(ValueError, 'different revision'):
            check_live.verify('old')

    def test_wrong_dataset(self):
        (self.root / 'data/timeentries.json').write_bytes(b'old')
        with self.assertRaisesRegex(ValueError, 'Mismatched live bytes'):
            check_live.verify('abc')

    def test_rebuilt_manifest_on_same_commit(self):
        (self.root / 'release.json').write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError, 'Live manifest differs'):
            check_live.verify('abc')

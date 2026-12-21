import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import movie


class StallTest(unittest.TestCase):
    def run_script(self, code, stall=1.0, merge=30):
        with mock.patch.object(movie, "STALL_TIMEOUT", stall), mock.patch.object(movie, "MERGE_TIMEOUT", merge), mock.patch.object(movie, "log"):
            return movie.run_download([sys.executable, "-u", "-c", code])

    def test_a_silent_download_is_stopped(self):
        rc, stalled = self.run_script("import time; print('start'); time.sleep(20)")
        self.assertTrue(stalled)
        self.assertNotEqual(rc, 0)

    def test_a_finished_download_is_not_stalled(self):
        self.assertEqual(self.run_script("print('done')", stall=10), (0, False))

    def test_a_quiet_merge_gets_more_time(self):
        rc, stalled = self.run_script("import time; print('[Merger] Merging formats'); time.sleep(2)")
        self.assertEqual((rc, stalled), (0, False))


if __name__ == "__main__":
    unittest.main()

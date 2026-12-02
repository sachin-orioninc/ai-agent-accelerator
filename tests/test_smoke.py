import sys
import unittest


class PythonRuntimeSmokeTest(unittest.TestCase):
    def test_running_with_python(self):
        self.assertEqual(sys.version_info.major, 3)


if __name__ == "__main__":
    unittest.main()

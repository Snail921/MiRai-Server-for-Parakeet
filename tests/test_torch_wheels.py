import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_torch_wheels import has_wheel
from pip._vendor.packaging.tags import Tag


class WheelAvailabilityTests(unittest.TestCase):
    def setUp(self):
        self.tags = {Tag("cp312", "cp312", "win_amd64")}

    def test_linux_release_does_not_imply_windows_support(self):
        html = '<a href="torch-2.11.0%2Bcu129-cp312-cp312-manylinux_2_28_x86_64.whl">wheel</a>'
        self.assertFalse(has_wheel(html, "torch", "2.11.0", self.tags))

    def test_both_packages_checked_independently(self):
        html = '<a href="torch-2.8.0%2Bcu129-cp312-cp312-win_amd64.whl#sha256=abc">wheel</a>'
        self.assertTrue(has_wheel(html, "torch", "2.8.0", self.tags))
        self.assertFalse(has_wheel(html, "torchaudio", "2.8.0", self.tags))

    def test_python_abi_must_match(self):
        html = '<a href="torchaudio-2.8.0%2Bcu129-cp313-cp313-win_amd64.whl">wheel</a>'
        self.assertFalse(has_wheel(html, "torchaudio", "2.8.0", self.tags))


if __name__ == "__main__":
    unittest.main()

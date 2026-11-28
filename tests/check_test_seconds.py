"""Run the whole suite once, as `python3 -m unittest discover -s tests -t .` does, and fail when any test fails or
takes more than LIMIT_SECONDS (issue #164). CI runs it in place of the plain discover. Not a test module.

`--durations` would do the timing, but it is new in Python 3.12 and CI also runs 3.11, so the time of each test
(setUp, the test and tearDown, like `--durations`) is taken here."""
import sys
import time
import unittest

LIMIT_SECONDS = 3.0


class Timed(unittest.TextTestResult):
    seconds = {}

    def startTest(self, test):
        self._start = time.perf_counter()
        super().startTest(test)

    def stopTest(self, test):
        super().stopTest(test)
        self.seconds[test.id()] = time.perf_counter() - self._start


def main():
    suite = unittest.defaultTestLoader.discover("tests", top_level_dir=".", pattern="test_*.py")
    result = unittest.TextTestRunner(resultclass=Timed).run(suite)
    slow = sorted(Timed.seconds.items(), key=lambda kv: -kv[1])
    print("Slowest tests:")
    for name, s in slow[:10]:
        print(f"{s:7.3f}s  {name}")
    over = [(name, s) for name, s in slow if s > LIMIT_SECONDS]
    if over:
        print(f"{len(over)} tests over {LIMIT_SECONDS} s: " + ", ".join(f"{n} ({s:.1f} s)" for n, s in over))
    return 0 if result.wasSuccessful() and result.testsRun and not over else 1


if __name__ == "__main__":
    sys.exit(main())

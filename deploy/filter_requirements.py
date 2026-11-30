import argparse
import re
import sys
GPU_ONLY = r"nvidia-|triton|cuda-"
TEST_ONLY = r"pytest|psutil==|iniconfig==|pluggy=="
parser = argparse.ArgumentParser(description="從 requirements.txt 移除只有 GPU 才需要的套件，未加 --keep-tests 時也移除測試套件")
parser.add_argument("--keep-tests", action="store_true")
args = parser.parse_args()
excluded = re.compile(f"({GPU_ONLY})" if args.keep_tests else f"({GPU_ONLY}|{TEST_ONLY})")
blocks = re.split(r"\n(?=[A-Za-z0-9])", sys.stdin.read())
sys.stdout.write("\n".join(block for block in blocks if not excluded.match(block)))
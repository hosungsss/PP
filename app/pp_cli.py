"""Installed entry point for the existing flat desktop source tree."""

import sys
from pathlib import Path


def main():
    root = str(Path(__file__).resolve().parent)
    if sys.path[0] != root:
        sys.path.insert(0, root)
    if sys.argv[1:] == ["doctor"]:
        from pp_ops import doctor

        return doctor()
    from filelock import Timeout

    try:
        import start
        start.main()
    except Timeout:
        sys.exit("다른 창을 닫고 다시 실행하세요.")
    except Exception:
        sys.exit("실행 실패 · pp doctor로 설치와 저장소 지원을 확인하세요.")


if __name__ == "__main__":
    sys.exit(main())

"""빌드 전 검사: exe 나 GitHub 에 올라갈 파일에 API 키가 섞이지 않았는지 본다. 실행: python check_keys.py

키가 보이면 파일 이름만 알려 주고(키는 화면에 찍지 않음) 끝내기 코드 1을 돌려준다.
"""
import os
import re
import sys

KEY = re.compile(rb"dpapi:[A-Za-z0-9+/]{40}|gsk_[A-Za-z0-9]{20}|AIza[0-9A-Za-z_\-]{30}"
                 rb"|AQ\.[0-9A-Za-z_\-]{30}|sk-[A-Za-z0-9_\-]{30}")
SKIP_DIRS = {"build", "dist", ".git", "__pycache__", ".venv", "venv"}


def find(root):
    """문제가 있는 파일 목록 (root 기준 이름)"""
    bad = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            path = os.path.join(folder, name)
            with open(path, "rb") as f:
                if name.lower() == "settings.json" or KEY.search(f.read()):
                    bad.append(os.path.relpath(path, root))
    return sorted(bad)


def others_in_dist(root):
    """dist 폴더에 exe 말고 있는 파일 (예: 키를 적어 둔 메모장 파일)"""
    dist = os.path.join(root, "dist")
    return sorted(n for n in os.listdir(dist) if not n.lower().endswith(".exe")) if os.path.isdir(dist) else []


def main():
    root = os.path.dirname(os.path.abspath(__file__))
    bad = find(root)
    for name in bad:
        print("  키로 보이는 글자나 설정 파일이 있습니다:", name)
    for name in others_in_dist(root):
        print(f"  주의: dist 폴더에 exe 말고 다른 파일이 있습니다: {name}  (GitHub에 함께 올리지 마세요)")
    if not bad:
        print("  이상 없음")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

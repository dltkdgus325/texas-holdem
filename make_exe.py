"""친구에게 줄 exe를 만듭니다. Python이 없는 Windows 컴퓨터에서도 켜집니다.

python -m pip install pyinstaller      처음 한 번만
python make_exe.py                     게임을 고친 뒤마다 다시
"""

import tempfile
from pathlib import Path

import PyInstaller.__main__

HERE = Path(__file__).parent
NAME = "텍사스 홀덤"

# 게임에 쓰지 않는데 함께 딸려 들어가 용량만 키우는 것들
UNUSED = ("numpy", "PIL", "tkinter", "setuptools", "pkg_resources", "unittest")


def main():
    with tempfile.TemporaryDirectory() as work:  # 만드는 중에 생기는 파일은 지웁니다.
        PyInstaller.__main__.run(
            [
                str(HERE / "play_gui.py"),
                "--onefile",
                "--windowed",  # 검은 창을 띄우지 않습니다.
                "--noconfirm",
                f"--name={NAME}",
                f"--icon={HERE / 'icon' / 'icon.ico'}",
                f"--add-data={HERE / 'icon' / 'window.png'};icon",
                f"--add-data={HERE / 'pro_stats.json'};.",
                f"--add-data={HERE / 'gto.txt'};.",
                f"--distpath={HERE}",
                f"--workpath={work}",
                f"--specpath={work}",
                *(f"--exclude-module={name}" for name in UNUSED),
            ]
        )


if __name__ == "__main__":
    main()

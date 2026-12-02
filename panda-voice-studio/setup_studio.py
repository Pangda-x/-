"""Prepare an isolated, offline-capable copy of the studio on Windows."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
from urllib.request import urlopen
import venv


ROOT = Path(__file__).resolve().parent
LOCAL = ROOT / ".local"
RELEASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
ASSETS = {
    "tts-models/sherpa-onnx-zipvoice-distill-int8-zh-en-emilia.tar.bz2":
        "77219c8b40f4ee8d73a7f902305ff6c1128ef9b54461c41b4ca6ed890b6c2803",
    "asr-models/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17.tar.bz2":
        "7d1efa2138a65b0b488df37f8b89e3d91a60676e416f515b952358d83dfd347e",
    "vocoder-models/vocos_24khz.onnx":
        "bcb3b970e384161c4d634f0bb9e999ff1c471b34c9bc0b1049a5014065ed3cc0",
    "tts-models/lexicon-en-us.txt":
        "8b67ae549a465eee78f92ecb74644ad90c3c58ce65f19c68baf85878a10ef73a",
}


def fetch(asset, digest, temp):
    name = asset.split("/")[-1]
    print("正在准备", name, flush=True)
    downloaded = temp / name
    with urlopen(RELEASE + asset, timeout=120) as src, downloaded.open("wb") as out:
        shutil.copyfileobj(src, out)
    with downloaded.open("rb") as src:
        if hashlib.file_digest(src, "sha256").hexdigest() != digest:
            raise RuntimeError("下载内容有变化，请重新核对下载文件。")
    if name.endswith(".tar.bz2"):
        with tarfile.open(downloaded) as archive:
            archive.extractall(temp, filter="data")
        folder = name.removesuffix(".tar.bz2")
        shutil.copytree(temp / folder, LOCAL / folder, dirs_exist_ok=True)
    else:
        downloaded.replace(LOCAL / name)


def main():
    if sys.platform != "win32" or sys.version_info[:2] != (3, 12):
        sys.exit("请在 Windows 上使用 Python 3.12 运行。")
    LOCAL.mkdir(exist_ok=True)
    venv.EnvBuilder(with_pip=True).create(LOCAL / "py")
    python = LOCAL / "py" / "Scripts" / "python.exe"
    subprocess.run([python, "-m", "pip", "install", "sherpa-onnx==2.0.3", "numpy==2.5.5",
                    "imageio-ffmpeg==0.6.0", "cn2an==0.5.23"], check=True)
    command = "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"
    ffmpeg = subprocess.check_output([python, "-X", "utf8", "-c", command], encoding="utf-8").strip()
    shutil.copy2(ffmpeg, LOCAL / "ffmpeg.exe")
    with tempfile.TemporaryDirectory(dir=LOCAL) as folder:
        for asset, digest in ASSETS.items():
            fetch(asset, digest, Path(folder))
    print("已装好，双击「打开胖达配音室.cmd」即可使用。")


if __name__ == "__main__":
    main()

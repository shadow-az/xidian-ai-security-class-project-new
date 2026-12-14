"""Windows launcher for the local Research Studio workbench."""
import ctypes
import http.client
import os
from pathlib import Path
import subprocess
import time


ROOT = Path(__file__).resolve().parent
PYTHON = ROOT / "projects/project-04-Intelligence Gathering/.venv/Scripts/python.exe"
LOG = ROOT / "output/workflow-start.log"
HOST = "127.0.0.1"
PORT = 8802


def ready(port):
    conn = http.client.HTTPConnection(HOST, port, timeout=3)
    try:
        # Windows can take more than a second to reject an unused loopback port.
        try:
            conn.connect()
        except (ConnectionRefusedError, TimeoutError):
            return False
        conn.request("GET", "/")
        response = conn.getresponse()
        page = response.read(32768)
        if response.status == 200 and b"/assets/studio.css" in page and b"Research Studio" in page:
            return True
        raise RuntimeError(f"端口 {port} 已被其他服务占用。请释放该端口后重试。")
    except (TimeoutError, ConnectionResetError, http.client.RemoteDisconnected):
        # A listener exists but has not served the UI yet. Avoid a second server.
        return None
    finally:
        conn.close()


def start(port=PORT):
    url = f"http://{HOST}:{port}/"
    status = ready(port)
    if status:
        return url
    if status is None:
        for _ in range(4):
            time.sleep(0.35)
            status = ready(port)
            if status:
                return url
            if status is False:
                break
        else:
            raise RuntimeError(f"端口 {port} 已连接，但工作流首页没有响应。请检查本机服务。")
    if not PYTHON.is_file():
        raise FileNotFoundError(f"未找到项目 04 的 Python 环境。\n{PYTHON}")
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("ab") as log:
        process = subprocess.Popen(
            [str(PYTHON), "-X", "utf8", "-m", "uvicorn", "workflow_web:app",
             "--host", HOST, "--port", str(port), "--no-access-log"],
            cwd=ROOT / "workflow", stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        time.sleep(0.35)
        if ready(port):
            return url
        if process.poll() is not None:
            raise RuntimeError(f"工作流服务启动失败，请查看日志。\n{LOG}")
    raise RuntimeError(f"等待工作流启动超时，请稍后重试。\n{LOG}")


def main():
    # Ignore additional clicks while another launcher is waiting for startup.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel.CreateMutexW(None, False, "Local\\ResearchStudioLauncher8802")
    if handle and ctypes.get_last_error() == 183:
        return
    try:
        os.startfile(start())
    except Exception as exc:
        ctypes.windll.user32.MessageBoxW(None, str(exc), "研序 · 启动失败", 0x10)


if __name__ == "__main__":
    main()

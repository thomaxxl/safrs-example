import os, socket, threading, webbrowser, time, urllib.request
import uvicorn

port = int(os.environ["REVIEW_PORT"])
url = f"http://127.0.0.1:{port}/"


def launch():
    for _ in range(1200):
        try:
            with urllib.request.urlopen(url + "healthz", timeout=1) as r:
                if r.status == 200:
                    break
        except OSError:
            time.sleep(0.5)
    else:
        return
    if webbrowser.open(url + "#access=" + os.environ["REVIEW_TOKEN"]):
        print("Private browser launch requested", flush=True)


if __name__ == "__main__":
    sock = socket.socket()
    sock.bind(("127.0.0.1", port))
    if os.getenv("REVIEW_TOKEN"):
        threading.Thread(target=launch, daemon=True).start()
    else:
        print(url, flush=True)
    uvicorn.Server(
        uvicorn.Config(
            "app:app", access_log=False, log_level="critical", proxy_headers=False
        )
    ).run(sockets=[sock])

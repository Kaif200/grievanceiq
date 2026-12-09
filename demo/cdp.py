"""Tiny Chrome DevTools Protocol driver (needs only `websockets`). Drives the LOCAL app to capture demo frames."""
import asyncio, base64, json, os, subprocess, time, urllib.request
import websockets

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PORT = 9333


class Chrome:
    def __init__(self, profile):
        self.profile = profile; self.proc = None; self.ws = None; self.n = 0

    async def start(self):
        self.proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={PORT}", f"--user-data-dir={self.profile}",
                                      "--window-size=1920,1080", "--hide-scrollbars", "--no-first-run", "--disable-gpu", "about:blank"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json"))
                page = [t for t in tabs if t["type"] == "page"][0]
                break
            except Exception:
                time.sleep(0.5)
        self.ws = await websockets.connect(page["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024)
        await self.send("Page.enable"); await self.send("Runtime.enable")
        await self.send("Emulation.setDeviceMetricsOverride", width=1920, height=1080, deviceScaleFactor=1, mobile=False)

    async def send(self, method, **params):
        self.n += 1; i = self.n
        await self.ws.send(json.dumps({"id": i, "method": method, "params": params}))
        while True:
            m = json.loads(await self.ws.recv())
            if m.get("id") == i:
                if "error" in m: raise RuntimeError(f"{method}: {m['error']}")
                return m.get("result", {})

    async def ev(self, js):
        r = await self.send("Runtime.evaluate", expression=js, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r: raise RuntimeError(str(r["exceptionDetails"])[:400])
        return r["result"].get("value")

    async def goto(self, url, wait=1.5):
        await self.send("Page.navigate", url=url); await asyncio.sleep(wait)

    async def shot(self, path):
        r = await self.send("Page.captureScreenshot", format="png")
        open(path, "wb").write(base64.b64decode(r["data"]))

    async def html(self, html, path):
        await self.send("Page.navigate", url="about:blank"); await asyncio.sleep(0.2)
        await self.ev("document.open();document.write(" + json.dumps(html) + ");document.close();")
        await asyncio.sleep(0.6); await self.shot(path)

    def stop(self):
        try:
            if self.proc: self.proc.terminate()
        except Exception: pass

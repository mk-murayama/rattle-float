"""Optional Chromium checks for index.html or a bundled offline file."""

import argparse
import shutil
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FORMATS = {
    "d128": 128,
    "d64": 64,
    "d32": 32,
    "f128": 128,
    "f80": 80,
    "f64": 64,
    "f32": 32,
    "f16": 16,
    "bf16": 16,
    "e4m3fn": 8,
    "e5m2": 8,
}


class Local(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def check(page, locale, width, folder):
    def screenshot(name):
        if folder:
            page.screenshot(path=folder / f"{name}-{width}.png", full_page=True)

    def layout():
        assert page.evaluate("document.body.scrollWidth <= innerWidth")
        clipped = page.evaluate("""Array.from(document.querySelectorAll(
          'section,.axis,.row,.bits,.buttons,code,nav,.layout'
        )).filter(n => n.scrollWidth > n.clientWidth + 1).map(n => n.className || n.id)""")
        assert not clipped, (width, clipped)

    def value(target):
        return page.locator("#" + target).inner_text()

    assert page.locator("html").get_attribute("lang") == locale[:2]
    assert page.locator("#rows button").count() == 11
    assert value("literal") == "0x3ffb999999999999999999999999999au128"
    assert value("difference") == "+4.81482e-36"
    screenshot("lab")
    layout()
    page.locator('[data-copy="literal"]').click()
    expect(page.locator("#message")).not_to_have_text("")
    assert page.evaluate("navigator.clipboard.readText()") == value("literal")
    page.locator("#expansion summary").click()
    page.locator('[data-name="d128"]').click()
    assert value("difference") == "0"
    assert value("exact") == "0.1"
    page.locator("#decimal").fill("1.20")
    assert value("exact") == "1.20"
    page.locator('[data-name="f128"]').click()
    page.locator("#expansion summary").click()
    page.locator('[data-step="112"]').click()
    assert value("literal") == "0x3fff0000000000000000000000000001u128"
    assert value("difference") == "0"
    for name, size in FORMATS.items():
        page.locator(f'[data-name="{name}"]').click()
        assert page.locator("#lab-bits span").count() == size
        assert value("chosen") == name
        assert len(value("wire").split()) == (16 if name == "f80" else size // 8)
        layout()
    page.locator('[data-name="f64"]').click()
    assert value("literal") == "0x3ff0000000000000u64"
    page.locator("#rounding").select_option("3")
    assert value("literal") == "0x3ff0000000000001u64"
    page.locator("#decimal").fill("-0")
    assert value("literal") == "0x8000000000000000u64"
    for bad in ("", "12.0.3", "<html>", "9" * 20001):
        page.locator("#decimal").fill(bad)
        assert page.locator("#error").is_visible()
        assert page.locator("[data-copy=literal]").is_disabled()
        assert value("literal") == "—"
    page.locator("#decimal").fill("-1e-4932")
    assert "UNDERFLOW" in value("status")
    page.locator("[data-name=f128]").click()
    layout()
    page.locator("#orbit-link").click()
    page.wait_for_selector("#chart")
    assert page.locator("#xbits span").count() == 64
    assert value("frame") == "030"
    screenshot("orbit")
    layout()
    for name, size in FORMATS.items():
        page.locator("#precision").select_option(name)
        assert page.locator("#xbits span").count() == size
        assert page.locator("#ybits span").count() == size
        assert page.locator("#jump").is_disabled() == (size == 8)
        assert not page.locator("#track").get_attribute("d").endswith("Z")
        assert (
            value("hit-count")
            == str({"bf16": 8, "f16": 11, "e5m2": 0, "e4m3fn": 0}.get(name, 10)) + " / 240"
        )
        layout()
        if size == 8:
            screenshot(name)
            continue
        page.locator("#jump").click()
        assert value("frame") == "192"
        assert page.locator("#orbit-panel.contact").count() == 1
        if name == "f128":
            screenshot("hit")
        page.locator("#prev").click()
        assert page.locator("#orbit-panel.contact").count() == 0
        page.locator("#next").click()
    page.locator("#lang").click()
    assert page.locator("html").get_attribute("lang") == ("en" if locale == "ja-JP" else "ja")
    page.locator("#seek").press("End")
    assert value("frame") == "240"
    page.locator("#next").click()
    assert value("frame") == "001"
    page.locator("#speed").select_option("2")
    page.locator("#play").click()
    expect(page.locator("#frame")).not_to_have_text("001")
    page.locator("#play").click()
    page.locator("#lab-link").click()
    page.wait_for_selector("#decimal")
    assert page.locator("#decimal").input_value() == "-1e-4932"
    assert value("chosen") == "f128"
    layout()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", type=Path, default=ROOT / "index.html")
    parser.add_argument("--shots", type=Path)
    args = parser.parse_args()
    if args.shots:
        args.shots.mkdir(exist_ok=True, parents=True)
    urls = set()
    errors = []
    handler = partial(Local, directory=str(args.file.resolve().parent))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, sync_playwright() as p:
        Thread(target=server.serve_forever, daemon=True).start()
        origin = f"http://127.0.0.1:{server.server_port}"
        browser = p.chromium.launch(executable_path=shutil.which("chromium"), headless=True)
        for locale, w, h in [
            ("ja-JP", 1350, 930),
            ("en-US", 1200, 940),
            ("ja-JP", 390, 850),
            ("en-US", 320, 790),
        ]:
            page = browser.new_page(
                locale=locale, reduced_motion="reduce", viewport={"width": w, "height": h}
            )
            page.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=origin)
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.on("console", lambda c: errors.append(c.text) if c.type == "error" else None)
            page.on("request", lambda r: urls.add(r.url))
            page.goto(f"{origin}/{args.file.name}")
            assert not errors, errors
            # Exercise every control without network access after initial load.
            page.context.set_offline(True)
            assert page.evaluate("navigator.onLine === false")
            page.set_default_timeout(4000)
            check(page, locale, w, args.shots)
            assert not errors, errors
            print(locale, w, "passed", flush=True)
            page.close()
        browser.close()
        server.shutdown()
    assert all(url.startswith(origin + "/") for url in urls)
    if args.file.name != "index.html":
        assert len(urls) == 1, urls


if __name__ == "__main__":
    main()

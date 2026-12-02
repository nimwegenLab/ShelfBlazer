"""The app icon: linked from every page (also the login page), a web app manifest that points at real files of the right size,
and all of it reachable without signing in (a phone fetches the icon when the person adds the page to the home screen)."""
import json, pathlib, re, struct, unittest

from test_app import Base

ICONS = pathlib.Path(__file__).resolve().parents[1] / "shelfblazer_app" / "static" / "app-icon"


def png_size(data):
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", data[16:24])


class TestAppIcon(Base):
    def test_every_page_links_the_icon_and_the_manifest(self):
        for page in (self.client().get("/login").text, self.client("alice").get("/").text):
            self.assertIn('<link rel="apple-touch-icon" href="/static/app-icon/apple-touch-icon.png">', page)
            png = '<link rel="icon" href="/static/app-icon/favicon-32.png" sizes="32x32" type="image/png">'
            svg = '<link rel="icon" href="/static/app-icon/favicon.svg" sizes="any" type="image/svg+xml">'
            self.assertIn(png + svg, page)                  # the SVG last: browsers that can use it take it
            self.assertIn('<link rel="manifest" href="/static/app-icon/manifest.webmanifest">', page)
            self.assertIn('<meta name="apple-mobile-web-app-title" content="ShelfBlazer">', page)

    def test_the_linked_files_are_served_without_signing_in(self):
        anon = self.client()
        for path in re.findall(r'href="(/static/app-icon/[^"]+)"', anon.get("/login").text):
            r = anon.get(path)
            self.assertEqual(r.status_code, 200, path)
            self.assertGreater(len(r.content), 100, path)

    def test_the_tab_icon_may_use_its_own_style_to_follow_day_and_night(self):
        r = self.client().get("/static/app-icon/favicon.svg")
        self.assertIn("prefers-color-scheme:dark", r.text)
        self.assertEqual(r.headers["content-security-policy"], "default-src 'none'; style-src 'unsafe-inline'")
        for path in ("/login", "/static/style.css", "/static/app-icon/icon.svg"):          # everything else stays strict
            self.assertNotIn("unsafe-inline", self.client().get(path).headers["content-security-policy"], path)

    def test_the_manifest_points_at_real_icons_of_the_stated_size(self):
        r = self.client().get("/static/app-icon/manifest.webmanifest")
        self.assertIn("json", r.headers["content-type"])
        manifest = json.loads(r.text)
        self.assertEqual((manifest["name"], manifest["display"], manifest["start_url"]), ("ShelfBlazer", "standalone", "/"))
        self.assertIn("maskable", {i["purpose"] for i in manifest["icons"]})
        for icon in manifest["icons"]:
            w, h = (int(n) for n in icon["sizes"].split("x"))
            body = self.client().get(icon["src"]).content
            self.assertEqual(png_size(body), (w, h), icon["src"])

    def test_the_home_screen_icon_is_180_pixels_square(self):
        self.assertEqual(png_size((ICONS / "apple-touch-icon.png").read_bytes()), (180, 180))


if __name__ == "__main__":
    unittest.main()

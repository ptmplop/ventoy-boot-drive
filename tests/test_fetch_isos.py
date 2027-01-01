#!/usr/bin/env python3
"""Runs scripts/fetch-isos.py against a scratch folder and a small catalog served
from this machine. Standard library only, for Linux, macOS and Windows:

    python3 tests/test_fetch_isos.py
"""
import functools, hashlib, http.server, importlib.util, json, os, shutil, subprocess, sys, tempfile, threading, unittest, zipfile

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "fetch-isos.py")
spec = importlib.util.spec_from_file_location("fetch_isos", SCRIPT)
fetch_isos = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch_isos)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class FetchTest(unittest.TestCase):
    def setUp(self):
        # Brackets, a space and a non-ASCII letter: all legal in a folder name.
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="boot drive [\u00e9] "))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.web, self.drive = self.at("web"), self.at("drive")
        for folder in (self.web, self.drive, self.at("repo", "scripts")):
            os.makedirs(folder)
        shutil.copy(SCRIPT, self.at("repo", "scripts"))
        server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(Quiet, directory=self.web))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}/"

    def at(self, *parts):
        return os.path.join(self.tmp, *parts)

    def write(self, folder, path, data=b"x"):
        path = os.path.join(folder, *path.strip("/").split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def entry(self, path, served, data=None, **more):
        """A catalog entry for a file on the web server (written there if data is given)."""
        if data is not None:
            self.write(self.web, served, data)
        return dict(path=path, url=self.url + served, sha256=fetch_isos.sha256(os.path.join(self.web, served)), **more)

    def catalog(self, isos, extras=()):
        with open(self.at("repo", "catalog.json"), "w", encoding="utf-8") as f:
            json.dump({"isos": list(isos), "extras": list(extras)}, f)

    def run_script(self, *args):
        """(exit code, {path: status}) of one run."""
        r = subprocess.run([sys.executable, self.at("repo", "scripts", "fetch-isos.py"), self.drive, *args],
                           capture_output=True, text=True, env={**os.environ, "NO_PROXY": "127.0.0.1"})
        self.assertNotIn("Traceback", r.stderr, r.stderr)
        lines = [line.partition(" /") for line in r.stdout.splitlines() if " /" in line]
        return r.returncode, {"/" + path: status.strip() for status, _, path in lines}

    def on_drive(self):
        return sorted("/" + os.path.relpath(os.path.join(root, f), self.drive).replace(os.sep, "/")
                      for root, _, files in os.walk(self.drive) for f in files)

    def test_download_then_prune(self):
        with zipfile.ZipFile(os.path.join(self.web, "mem.iso.zip"), "w") as z:
            z.writestr("readme.txt", "no")
            z.writestr("mem.iso", b"memtest")
        manual = dict(path="/Windows/win-2.iso", url=None, source="by hand", sha256=hashlib.sha256(b"win").hexdigest())
        self.catalog([self.entry("/Linux/Distro/distro-2.iso", "distro-2.iso", b"distro 2"),
                      self.entry("/Tools/mem.iso", "mem.iso.zip", unzip=True), manual])

        code, status = self.run_script()
        self.assertEqual(code, 1, "a missing manual file is reported in the exit code")
        self.assertEqual(status, {"/Linux/Distro/distro-2.iso": "downloaded + verified",
                                  "/Tools/mem.iso": "downloaded + verified",
                                  "/Windows/win-2.iso": "MISSING (manual: by hand)"})
        self.assertEqual(self.on_drive(), ["/Linux/Distro/distro-2.iso", "/Tools/mem.iso"])

        # Old versions are listed, and nothing else is.
        self.write(self.drive, "/Linux/Distro/distro-1.iso")
        self.write(self.drive, "/Windows/win-1.iso")
        self.write(self.drive, "/Windows/notes.txt")
        self.write(self.drive, "/Mine/own.iso")
        code, status = self.run_script()
        self.assertEqual(status["/Linux/Distro/distro-2.iso"], "present")
        self.assertEqual({p for p, s in status.items() if s == "not in catalog"},
                         {"/Linux/Distro/distro-1.iso",
                          "/Windows/win-1.iso (--prune keeps it until /Windows/win-2.iso is on the drive)"})

        # Prune deletes that list, but keeps a version whose replacement isn't here yet.
        code, _ = self.run_script("--prune")
        self.assertEqual(code, 0)
        self.assertEqual(self.on_drive(), ["/Linux/Distro/distro-2.iso", "/Mine/own.iso", "/Tools/mem.iso",
                                           "/Windows/notes.txt", "/Windows/win-1.iso"])
        self.write(self.drive, "/Windows/win-2.iso", b"win")
        self.run_script("--prune")
        self.assertEqual(self.on_drive(), ["/Linux/Distro/distro-2.iso", "/Mine/own.iso", "/Tools/mem.iso",
                                           "/Windows/notes.txt", "/Windows/win-2.iso"])

        code, status = self.run_script("--verify")
        self.assertEqual((code, status["/Windows/win-2.iso"]), (0, "verified"))
        self.write(self.drive, "/Linux/Distro/distro-2.iso", b"bit rot")
        code, status = self.run_script("--verify")
        self.assertEqual((code, status["/Linux/Distro/distro-2.iso"]), (1, "CHECKSUM MISMATCH"))

    def test_wrong_checksum_is_not_kept(self):
        self.catalog([dict(self.entry("/Linux/distro-2.iso", "distro-2.iso", b"tampered"), sha256="0" * 64)])
        code, status = self.run_script()
        self.assertEqual(code, 1)
        self.assertTrue(status["/Linux/distro-2.iso"].startswith("FAILED (SHA-256"), status)
        self.assertEqual(self.on_drive(), [])

    def test_folder_names_in_another_case(self):
        old = os.path.join(self.drive, "linux", "DISTRO", "distro-1.iso")
        catalog = {"isos": [dict(path="/Linux/Distro/distro-2.iso", url=None)]}
        self.assertEqual(fetch_isos.waiting_for(catalog, self.drive, [old]), {old: ["/Linux/Distro/distro-2.iso"]})

    @unittest.skipUnless(fetch_isos.iso_tar(), "needs bsdtar (libarchive-tools)")
    def test_driver_disc_is_unpacked_and_hidden(self):
        self.write(self.at("disc"), "/amd64/driver.sys", b"driver")
        self.write(self.at("disc"), "/readme.txt", b"hello")
        subprocess.run([fetch_isos.iso_tar(), "--format", "iso9660", "-cf", os.path.join(self.web, "drv-2.iso"),
                        "-C", self.at("disc"), "amd64", "readme.txt"], check=True)
        self.catalog([], [self.entry("/Drivers/drv-2.iso", "drv-2.iso", extract_to="/Drivers/drv-2")])
        self.write(self.drive, "/Drivers/drv-1.iso")
        self.write(self.drive, "/Drivers/drv-1/amd64/driver.sys")
        code, status = self.run_script()
        self.assertEqual(code, 0, status)
        new = ["/Drivers/.ventoyignore", "/Drivers/drv-2.iso", "/Drivers/drv-2/amd64/driver.sys", "/Drivers/drv-2/readme.txt"]
        self.assertEqual(self.on_drive(), sorted(new + ["/Drivers/drv-1.iso", "/Drivers/drv-1/amd64/driver.sys"]))
        self.run_script("--prune")
        self.assertEqual(self.on_drive(), new)
        with open(os.path.join(self.drive, "Drivers", "drv-2", "amd64", "driver.sys"), "rb") as f:
            self.assertEqual(f.read(), b"driver")


if __name__ == "__main__":
    unittest.main()

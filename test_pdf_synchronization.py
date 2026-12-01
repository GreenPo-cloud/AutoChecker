import datetime
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import Mock, patch
from uuid import uuid4

import AutoChecker as ac


class PDFSynchronizationTest(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(ac, "DESKTOP_DIR", root))
        self.today = f"{datetime.date.today():%d.%m.%Y}"
        self.backend = ac.AutoCheckerNetworkBackend()
        self.backend.downloads = root / "main"
        self.backend.downloads.mkdir()
        self.downloads = root / "support"
        self.downloads.mkdir()
        self.client = ac.AutoCheckerNetworkClient("test-token", "test-client")
        self.enterContext(patch.object(self.client, "get_manifest", side_effect=self.backend.get_file_manifest))
        self.upload = self.enterContext(patch.object(self.client, "upload_file", side_effect=self.upload_file))
        self.worker = {
            "SUPPORT": True,
            "NAME": "Test",
            "LOCAL_DOWNLOADS": self.downloads,
            "DOWNLOAD_DIRECTORIES": [self.downloads],
            "NETWORK_CLIENT": self.client,
        }

    def upload_file(self, path, name, *, preserve_existing=False):
        data = path.read_bytes()
        return self.backend.save_uploaded_file({
            "request_id": uuid4().hex,
            "name": name,
            "filename": path.name,
            "sha256": hashlib.sha256(data).hexdigest(),
            "preserve_existing": preserve_existing,
        }, data)

    def part(self, number):
        return f"{self.today} Part {number}.pdf"

    def label(self, number):
        return f"{self.today} Part {number} (Label).pdf"

    @staticmethod
    def write_pdf(path, height):
        writer = ac.PdfWriter()
        try:
            writer.add_blank_page(width=200, height=height)
            with path.open("wb") as file:
                writer.write(file)
        finally:
            writer.close()

    def process_raw(self):
        for _ in range(2):
            ac.process_pending_admin_download_files(self.worker, self.client)

    def test_main_allocates_part_and_deduplicates_raw_retries(self):
        # A JSON-only part also occupies its number.
        (self.backend.downloads / f"{self.today} Part 1 (Order).json").write_text("{}")
        raw = self.downloads / "mpdf.pdf"
        raw.write_bytes(b"%PDF- new orders")
        self.assertEqual(self.upload_file(raw, "Test")["filename"], self.part(2))
        self.assertEqual(self.upload_file(raw, "Test")["filename"], self.part(2))
        self.assertFalse((self.backend.downloads / self.part(3)).exists())

    def test_support_uses_its_assigned_order_part_for_label_draft(self):
        self.write_pdf(self.downloads / "mpdf.pdf", 100)
        with patch.object(ac, "notify_ups_access_points") as notify:
            self.process_raw()
        notify.assert_called_once_with(self.downloads / self.part(1))
        (self.downloads / self.part(2)).write_bytes(b"%PDF- incoming part")
        self.write_pdf(self.downloads / "qwe.pdf", 200)
        self.write_pdf(self.downloads / "qwez.pdf", 300)
        self.process_raw()
        draft = ac.launcher_label_drafts(self.downloads) / self.label(1)
        self.assertTrue(draft.is_file())
        self.assertFalse((self.backend.downloads / self.label(1)).exists())
        self.assertEqual(self.upload.call_count, 1)
        self.assertTrue(ac.send_launcher_label_part(self.worker, 1))
        label = self.backend.downloads / self.label(1)
        reader = ac.read_pdf_without_leading_junk(label)
        self.assertEqual([int(page.mediabox.height) for page in reader.pages], [200, 300])
        self.assertFalse(draft.exists())
        self.assertEqual((self.downloads / self.label(1)).read_bytes(), label.read_bytes())

    def test_main_draft_is_not_in_manifest_until_explicit_publish(self):
        downloads = self.backend.downloads
        self.worker.update(SUPPORT=False, LOCAL_DOWNLOADS=downloads, DOWNLOAD_DIRECTORIES=[downloads])
        self.write_pdf(downloads / self.part(1), 100)
        self.write_pdf(downloads / "qwe.pdf", 200)
        self.process_raw()
        names = {entry["name"] for entry in self.backend.get_file_manifest()["files"]}
        self.assertNotIn(self.label(1), names)
        self.assertTrue(ac.send_launcher_label_part(self.worker, 1))
        names = {entry["name"] for entry in self.backend.get_file_manifest()["files"]}
        self.assertIn(self.label(1), names)

    def test_offer_only_local_orders_and_changes(self):
        data = b"%PDF- test orders"
        downloaded = self.downloads / self.part(1)
        downloaded.write_bytes(data)
        # The server no longer lists the downloaded file. Do not re-upload it.
        self.client._remember_downloaded_pdf(downloaded, hashlib.sha256(data).hexdigest())
        fresh = self.downloads / self.part(2)
        fresh.write_bytes(data)
        change = self.downloads / f"Change Label #1234567 ({self.today}).pdf"
        change.write_bytes(data)
        (self.downloads / self.label(2)).write_bytes(data)
        for _ in range(3):
            ac.publish_support_downloads(self.worker, self.client)
        self.assertCountEqual(
            [call.args[0] for call in self.upload.call_args_list],
            [fresh, change],
        )
        self.assertTrue(all(call.kwargs["preserve_existing"] for call in self.upload.call_args_list))

    def test_conflict_never_overwrites_main_and_pull_preserves_local_copy(self):
        original = self.backend.downloads / self.part(1)
        original.write_bytes(b"%PDF- authoritative")
        local = self.downloads / self.part(1)
        local.write_bytes(b"%PDF- local version")
        with self.assertRaises(ac.NetworkAPIError) as error:
            self.upload_file(local, "Test", preserve_existing=True)
        self.assertEqual(error.exception.status, 409)
        self.assertEqual(original.read_bytes(), b"%PDF- authoritative")
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.headers = {"Content-Length": str(original.stat().st_size)}
        response.iter_content.return_value = [original.read_bytes()]
        with patch.object(self.client, "_request", return_value=response):
            self.client.sync_files(self.downloads)
        self.assertEqual(local.read_bytes(), original.read_bytes())
        conflicts = self.downloads / ".AutoChecker_file_sync" / "Conflicts"
        backup, = conflicts.glob(f"*/{self.part(1)}")
        self.assertEqual(backup.read_bytes(), b"%PDF- local version")


if __name__ == "__main__":
    main()

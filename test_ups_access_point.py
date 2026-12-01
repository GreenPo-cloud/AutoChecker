from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

import AutoChecker as ac


class UPSAccessPointTest(TestCase):
    def test_sound_requires_access_point_and_tracking_on_same_order(self):
        orders = "\n".join([
            "#1234567 Common type\nCustomer A\n☐ Item - x1\nUPS Access Point",
            "#1234568 Common type\nCustomer B\n☐ Item - x1\nUPS Standard\n1ZR000000002",
            "#1234569 Common type\nCustomer C\n☐ Item - x1\nUPS Access Point\n1ZR",
            "#1234571 Common type\nCustomer E\n☐ Item - x1\n1ZR000000005\nUPS",
            "#1234570 Common type STEALTH\nCustomer D\n"
            "☐ Item - x1\nUPS Acces Point\n1ZR000000004",
        ])
        tracked_duplicate = orders[orders.index("#1234570"):]
        pages = [
            Mock(extract_text=Mock(return_value=orders)),
            Mock(extract_text=Mock(return_value=tracked_duplicate)),
        ]
        with (
            patch("pdfplumber.open") as open_pdf,
            patch.object(ac, "play_launcher_sound") as sound,
        ):
            open_pdf.return_value.__enter__.return_value.pages = pages
            self.assertEqual(ac.notify_ups_access_points(Path("Orders.pdf")), ["#1234570"])
        sound.assert_called_once_with("ups")

    def test_missing_tracking_alert_is_visible_but_silent(self):
        with (
            patch.object(ac, "print_console_red") as alert,
            patch.object(ac, "play_launcher_sound") as sound,
        ):
            self.assertEqual(
                ac.warn_RETAIL_orders_without_tracking({
                    "#1234567": {"delivery": "UPS", "tracking_number": ""},
                }),
                ["#1234567"],
            )
        alert.assert_called_once_with("XXX Order without tracking number: #1234567 (UPS)")
        sound.assert_not_called()

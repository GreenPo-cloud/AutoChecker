from collections import defaultdict
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import Mock, patch
from uuid import uuid4

import AutoChecker as ac


class RetailManualClaimTest(TestCase):
    order_id = "#1234567"

    def setUp(self):
        desktop = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(ac, "DESKTOP_DIR", desktop))
        self.enterContext(patch.object(ac, "MAIN_NETWORK_EVENTS", Queue()))
        self.worker = {
            "DEPARTMENT": "RETAIL",
            "NAME": "New Collector",
            "STATISTICS": desktop / "RETAIL" / "Statistik",
        }
        self.stats = ac.statistics_file(self.worker)
        self.backend = ac.AutoCheckerNetworkBackend()
        self.enterContext(patch.object(self.backend, "_worker", return_value=self.worker))

    def claim_manually(self, order_id, name):
        return self.backend.claim_order({
            "request_id": uuid4().hex,
            "order_id": order_id,
            "name": name,
        })

    def test_support_scan_opens_assigned_unfinished_order(self):
        ac.write_stat_file(self.stats, ["Postal Customer #1234567 Old Collector\n"])
        client = Mock()
        client.claim_order.side_effect = self.claim_manually
        support_worker = {
            **self.worker,
            "SUPPORT": True,
            "DISPLAY": Mock(),
            "NETWORK_CLIENT": client,
            "STATISTICS": self.stats.parent / "support",
        }
        orders = {self.order_id: []}
        with (
            patch.object(ac, "synchronize_network_worker_statistics"),
            patch.object(ac, "show_status") as show_status,
        ):
            order, _, _ = ac.process_scan(
                support_worker, {}, self.order_id, orders, None,
                defaultdict(int), defaultdict(int), set(), [], False, 0.0,
            )
        self.assertEqual(order, self.order_id)
        self.assertEqual(show_status.call_args.args[0], self.order_id)
        self.assertEqual(ac.read_stat_lines(self.stats), [
            "Postal Customer #1234567 Old Collector New Collector\n",
        ])
        self.assertEqual(
            self.claim_manually(self.order_id, self.worker["NAME"])["status"],
            "active",
        )

    def test_manual_claim_checks_live_completion_and_cancellation(self):
        cases = [
            ("Old +", "completed"),
            ("Old (+)", "completed"),
            ("Old + Change Label", "completed"),
            ("Old Cancelled Change Order Other", "cancelled"),
        ]
        for suffix, expected in cases:
            with self.subTest(suffix=suffix):
                lines = [f"Postal Customer {self.order_id} {suffix}\n"]
                ac.write_stat_file(self.stats, lines)
                with self.assertRaises(ac.NetworkAPIError) as raised:
                    self.claim_manually(self.order_id, self.worker["NAME"])
                self.assertEqual(raised.exception.status, 409)
                self.assertTrue(str(raised.exception).endswith(expected))
                self.assertEqual(ac.read_stat_lines(self.stats), lines)

        ac.write_stat_file(self.stats, [
            f"Postal Customer {self.order_id} Old + Change Order Other\n",
        ])
        self.assertEqual(
            self.claim_manually(self.order_id, self.worker["NAME"])["status"],
            "claimed",
        )

    def test_next_order_still_skips_an_assigned_order(self):
        ac.write_stat_file(self.stats, [
            "UPS 1ZR00001 Customer #1234567 Old Collector\n",
            "Postal Customer #1234568\n",
        ])
        self.assertEqual(ac.claim_RETAIL_order(self.worker, self.order_id), "assigned")
        self.assertEqual(
            ac.reserve_next_RETAIL_order(
                self.worker, {self.order_id: [], "#1234568": []},
                prefer_available_ups=True,
            ),
            "#1234568",
        )


if __name__ == "__main__":
    main()

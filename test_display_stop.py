from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from queue import Queue
from threading import Event
from unittest import TestCase, main
from unittest.mock import Mock, patch

import AutoChecker as ac


class DisplayStopTest(TestCase):
    def run_worker(self, *display_lines, scanner_line=None):
        display = Mock()
        display.readline.side_effect = display_lines
        scanner = Mock()
        scanner.readline.return_value = scanner_line
        camera = Mock()
        camera.read.return_value = (False, None)
        camera.get.return_value = 0
        reset, disconnected = Event(), Event()
        output = StringIO()
        identity = ac.CheckerIdentity("Collector", "RETAIL", 1)

        with (
            patch.object(ac, "open_display", return_value=display),
            patch.object(ac, "load_settings", return_value={}),
            patch.object(ac, "department_paths", return_value=(Path("."), Path("."))),
            patch.object(ac, "configure_worker_storage"),
            patch.object(ac, "WorkerPerformanceStats"),
            patch.object(ac, "_available_order_pdfs", return_value=[]),
            patch.object(ac, "load_RETAIL_orders_from_statistics", return_value={}),
            patch.object(ac, "sync_RETAIL_sort_queues"),
            patch.object(ac, "process_scan", return_value=(None, False, 0.0)) as scan,
            patch.object(ac.serial, "Serial", return_value=scanner),
            patch.object(ac.cv2, "VideoCapture", return_value=camera),
            patch.object(ac.cv2, "waitKey", return_value=-1),
            patch.object(ac.cv2, "destroyAllWindows"),
            redirect_stdout(output),
        ):
            ac.main(
                identity, 0, None, "COM1",
                "COM2" if scanner_line is not None else None,
                "display", {}, [], [], Queue(), Queue(), reset, disconnected,
                Event(),
            )
        self.assertIn("* Stop received for ", output.getvalue())
        self.assertNotIn("XXX", output.getvalue())
        self.assertEqual(display.readline.call_count, len(display_lines))
        self.assertFalse(reset.is_set())
        self.assertFalse(disconnected.is_set())
        display.close.assert_called_once_with()
        camera.release.assert_called_once_with()
        return scan

    def test_display_stop_does_not_depend_on_menu_fields(self):
        for line in (b"Stop:Other;RETAIL;2;New Printer;Scanner 2\n", b"Stop:\n"):
            with self.subTest(line=line):
                self.run_worker(line).assert_not_called()

    def test_scanner_stop_text_is_a_scan_not_a_stop(self):
        scan = self.run_worker(b"", b"Stop:\n", scanner_line=b"Stop:\n")
        scan.assert_called_once()
        self.assertEqual(scan.call_args.args[2], "Stop:")


if __name__ == "__main__":
    main()

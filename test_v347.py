from pathlib import Path

import AutoChecker as ac


class FakeDisplay:
    def __init__(self):
        self.writes = []
        self.flushes = 0

    def write(self, data):
        self.writes.append(data)
        return len(data)

    def flush(self):
        self.flushes += 1


def test_display_heartbeat_packet():
    display = FakeDisplay()
    ac.send_display_heartbeat(display)
    assert ac.DISPLAY_HEARTBEAT_INTERVAL == 3.0
    assert display.writes == [b"<PING>\n"]
    assert display.flushes == 1


def test_retail_up_repeat_status_and_order_details():
    printed = []
    original_print_pdf_page = ac.print_pdf_page
    original_check_lines = ac.RETAIL_UP_check_lines
    ac.print_pdf_page = lambda *args: printed.append(args)
    ac.RETAIL_UP_check_lines = lambda worker, order_id, settings: [
        "#ffff00 2 Large merch"
    ]
    worker = {
        "PRINTER": "Zebra",
        "LAST_PRINTED_LABEL": {
            "kind": "RETAIL_UP",
            "order_id": "#1234567",
            "pdf_path": str(Path("Labels.pdf")),
            "page_number": 8,
            "label_type": "UPS",
        },
    }
    try:
        status = ac.repeat_last_printed_label(worker)
        lines = ac.RETAIL_UP_repeat_display_lines(worker, {}, status)
    finally:
        ac.print_pdf_page = original_print_pdf_page
        ac.RETAIL_UP_check_lines = original_check_lines

    assert printed == [(Path("Labels.pdf"), 8, "Zebra", "UPS")]
    assert status == "+ Label printed again 1234567 page 8"
    assert lines == (
        "+ Label printed again 1234567 page 8",
        "#ffff00 2 Large merch",
    )


def test_retail_up_repeat_error_does_not_reuse_old_positions():
    worker = {
        "LAST_PRINTED_LABEL": {
            "kind": "RETAIL_UP",
            "order_id": "#1234567",
        },
    }
    assert ac.RETAIL_UP_repeat_display_lines(
        worker,
        {},
        "XXX Cannot repeat label: printer unavailable",
    ) == ("XXX Cannot repeat label: printer unavailable",)


if __name__ == "__main__":
    test_display_heartbeat_packet()
    test_retail_up_repeat_status_and_order_details()
    test_retail_up_repeat_error_does_not_reuse_old_positions()
    print("v3.47 tests passed")

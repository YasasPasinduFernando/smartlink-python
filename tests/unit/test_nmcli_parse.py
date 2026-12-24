"""nmcli parser unit tests (no live NM)."""

from smartlink.network.nmcli import _split_nmcli_line, parse_terse_table


def test_split_escaped_colons():
    assert _split_nmcli_line(r"uuid:My\:SSID:wifi") == ["uuid", "My:SSID", "wifi"]


def test_parse_table():
    stdout = "u1:Home:wifi:wlan0:yes\nu2:Work:wifi::no\n"
    rows = parse_terse_table(stdout, ["UUID", "NAME", "TYPE", "DEVICE", "ACTIVE"])
    assert rows[0]["NAME"] == "Home"
    assert rows[0]["ACTIVE"] == "yes"
    assert rows[1]["DEVICE"] == ""

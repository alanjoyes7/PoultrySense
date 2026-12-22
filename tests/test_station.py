"""Run without a board, a network connection, or live credentials."""

from types import SimpleNamespace

import pytest

from firmware.setup import commission, header, origin, select_port, station_calibration
from vision.compare_pair import combine


class Station:
    def __init__(self, probe="422", beam=True, spread=4):
        self.probe = probe
        self.commands = []
        self.armed = False
        self.states = iter([0, 0, int(beam), 0, 0])
        self.readings = iter([(1200, spread), (11200, 4), (1200, 3), (2200, 3)])

    def ask(self, cmd, timeout=None):
        self.commands.append(cmd)
        if cmd == "TAG":
            return "0099AB12"
        if cmd == "PROBE":
            return self.probe
        if cmd.startswith("ARM "):
            assert cmd == "ARM 1200 100000"
            self.armed = True
        return ""

    def raw(self):
        return next(self.readings)

    def status(self):
        return {
            "storage": "1",
            "wifi": "1",
            "clock": "1",
            "reader": "1",
            "beam": str(next(self.states)),
            "armed": str(int(self.armed)),
        }


def answers(prompt):
    if "reference mass in grams" in prompt:
        return "100"
    if "second, different" in prompt:
        return "10"
    if "Type ARM" in prompt:
        return "ARM"
    return ""


def test_station_happy_path():
    s = Station()
    commission(s, answers)
    assert s.armed
    assert s.commands == ["HOLD", "TAG", "TAG", "PROBE", "ARM 1200 100000"]


@pytest.mark.parametrize(
    "kwargs", [{"probe": "401"}, {"beam": False}, {"spread": 1000}]
)
def test_failed_check_never_arms(kwargs):
    s = Station(**kwargs)
    with pytest.raises(ValueError):
        commission(s, answers)
    assert not s.armed


def test_no_reset_without_confirmation():
    s = Station()
    s.armed = True
    with pytest.raises(ValueError, match="No calibration changes"):
        commission(s, answers)
    assert not s.commands


def test_signed_calibration():
    assert station_calibration((500, 4), (-9500, 4), (500, 4), 100) == (500, -100000)
    with pytest.raises(ValueError):
        station_calibration((500, 4), (-9500, 4), (620, 4), 100)


def test_ports():
    ports = [SimpleNamespace(device="COM4"), SimpleNamespace(device="COM9")]
    assert select_port(ports, "com4") == "COM4"
    assert select_port(ports[:1]) == "COM4"
    for subset in ([], ports):
        with pytest.raises(ValueError):
            select_port(subset)
    with pytest.raises(ValueError):
        select_port(ports, "COM3")


def test_station_secrets():
    for value in (
        "http://example.org",
        "https://user@host.example",
        "https://host.org/a",
    ):
        with pytest.raises(ValueError):
            origin(value)
    cfg = header(
        "https://example.org",
        "d" * 40,
        'x"\n#define HACK',
        "realpass",
        "-----BEGIN CERTIFICATE-----\nYWJj\n-----END CERTIFICATE-----\n",
    )
    assert "realpass" not in cfg and "#define HACK" not in cfg
    assert "ENABLE_FEEDER 0" in cfg and "GUIDED_STATION 1" in cfg


def test_pair():
    bird = {"egg": False, "score": 0.7}
    egg = {"egg": True, "score": 0.8}
    assert combine(
        {"a": [bird, dict(egg, score=0.98)]}, {"a": [egg, dict(bird, score=0.99)]}
    ) == {"a": [egg, bird]}
    with pytest.raises(ValueError):
        combine({"a": []}, {"b": []})


def test_console_ignores_startup_messages_and_handles_errors():
    from firmware.setup import Console

    writes = []
    lines = iter(
        [
            b"PS SETUP REQUIRED\r\n",
            b"PS STATUS beam=0 reader=1 armed=0\r\n",
            b"PS RAW -20391 4\r\n",
            b"PS ERROR beam blocked\r\n",
            b"PS ARMED\r\n",
        ]
    )
    link = SimpleNamespace(
        write=writes.append,
        readline=lambda: next(lines),
        reset_input_buffer=lambda: None,
    )
    console = Console(link)
    assert console.status() == {"beam": "0", "reader": "1", "armed": "0"}
    assert console.raw() == (-20391, 4)
    with pytest.raises(ValueError, match="beam blocked"):
        console.raw()
    assert console.ask("ARM 50 -12000") == ""
    assert writes == [b"PS STATUS\n", b"PS RAW\n", b"PS RAW\n", b"PS ARM 50 -12000\n"]

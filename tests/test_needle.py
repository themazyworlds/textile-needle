from typing import Any

from needle import (
    DEFAULT_LAYER,
    Yarn,
    devices,
    env,
    hwmon,
    proc,
    run,
    socket,
    strand,
    sys,
)


class SampleYarn(Yarn):
    """Sample testing Yarn using capability-based strands."""

    def __init__(self) -> None:
        super().__init__(name="sample", layer=42)

    @strand(description="Launch an application")
    def launch(self, app_name: str, wait: bool = False) -> str:
        """Launch app documentation."""
        return f"launched {app_name} (wait={wait})"

    @strand(read=[devices.system.cpu, hwmon, proc.stat], timeout=10.0)
    def get_metrics(self) -> str:
        return "metrics"

    @strand(read=[env.cwd], write=[env.cwd], confirm=True)
    def save_config(self, key: str, val: str) -> str:
        return f"{key}={val}"

    @strand(read=[socket.hypr], write=[socket.hypr])
    def switch_ws(self, ws: int) -> str:
        return f"switched {ws}"

    @strand(read=[run.dbus.system_bus_socket], net=True, confirm=True)
    def sys_task(self) -> str:
        return "sys_done"


class DefaultLayerYarn(Yarn):
    """Yarn using default layer."""


def test_yarn_default_layer() -> None:
    yarn = DefaultLayerYarn()
    assert yarn.layer == DEFAULT_LAYER
    assert yarn.layer == 50


def test_yarn_reflection_and_strands() -> None:
    yarn = SampleYarn()
    assert yarn.name == "sample"
    assert yarn.layer == 42
    assert yarn.is_available() is True

    strands = yarn.get_strands()
    assert len(strands) == 5

    launch_strand = next(s for s in strands if s.name == "launch")
    assert launch_strand.description == "Launch an application"
    assert launch_strand.timeout == 30.0
    assert launch_strand.confirm is False
    assert launch_strand.net is False
    assert "app_name" in launch_strand.parameters
    assert launch_strand.parameters["app_name"]["type"] == "string"
    assert "app_name" in launch_strand.required
    assert "wait" in launch_strand.parameters
    assert launch_strand.parameters["wait"]["default"] is False

    # Execute handler directly
    assert launch_strand.handler is not None
    res = launch_strand.handler(app_name="firefox", wait=True)
    assert res == "launched firefox (wait=True)"

    # Verify telemetry strand paths
    obs_strand = next(s for s in strands if s.name == "get_metrics")
    assert obs_strand.timeout == 10.0
    assert any("/sys/devices/system/cpu" in p for p in obs_strand.read)
    assert any("/sys/class/hwmon" in p for p in obs_strand.read)
    assert any("/proc/stat" in p for p in obs_strand.read)
    assert obs_strand.write == ()

    # Verify mutating strand paths and confirmation flag
    mut_strand = next(s for s in strands if s.name == "save_config")
    assert mut_strand.confirm is True
    assert len(mut_strand.read) > 0
    assert len(mut_strand.write) > 0

    # Verify socket paths
    sock_strand = next(s for s in strands if s.name == "switch_ws")
    assert any("hypr" in p for p in sock_strand.read)
    assert any("hypr" in p for p in sock_strand.write)

    # Verify system D-Bus and network flag
    sys_strand = next(s for s in strands if s.name == "sys_task")
    assert sys_strand.net is True
    assert sys_strand.confirm is True
    assert any("/run/dbus/system_bus_socket" in p for p in sys_strand.read)


def test_semantic_roots() -> None:
    assert str(sys) == "/sys"
    assert str(devices.system.cpu) == "/sys/devices/system/cpu"
    assert "/sys/class/hwmon" in [str(p) for p in hwmon.get_landlock_paths()]
    assert any(str(p).startswith("/sys/devices") for p in hwmon.get_landlock_paths())
    assert str(run.dbus.system_bus_socket) == "/run/dbus/system_bus_socket"
    assert "hypr" in str(socket.hypr)


def test_yarn_manifest() -> None:
    manifest = SampleYarn().export_manifest()
    assert manifest["name"] == "sample"
    assert manifest["class_name"] == "SampleYarn"
    assert manifest["layer"] == 42
    assert len(manifest["strands"]) == 5

    launch_data = next(s for s in manifest["strands"] if s["name"] == "launch")
    assert launch_data["timeout"] == 30.0
    assert launch_data["confirm"] is False
    assert launch_data["net"] is False
    assert "app_name" in launch_data["parameters"]
    assert "wait" in launch_data["parameters"]


def test_yarn_settings_and_metadata() -> None:
    yarn = SampleYarn()
    yarn.set_user_settings({"custom_key": "custom_val"})
    assert yarn.settings["custom_key"] == "custom_val"
    assert yarn.settings.custom_key == "custom_val"

    strand_inst = next(s for s in yarn.strands if s.name == "launch")
    assert strand_inst.name == "launch"


class DictReturnYarn(Yarn):
    """Yarn returning structured dictionary and list results."""

    @strand
    def get_data(self) -> dict[str, Any]:
        return {"status": "ok", "count": 10}


def test_yarn_dict_result_serialization() -> None:
    yarn = DictReturnYarn()
    assert yarn.strands[0].name == "get_data"
    assert yarn.get_data() == {"status": "ok", "count": 10}


def test_python_type_to_schema() -> None:
    from typing import Literal

    from needle import python_type_to_schema

    schema_literal = python_type_to_schema(Literal["read", "write", "list", "find"])
    assert schema_literal == {"type": "string", "enum": ["read", "write", "list", "find"]}

    schema_list = python_type_to_schema(list[str] | None)
    assert schema_list == {"type": "array", "items": {"type": "string"}}

    schema_bare_list = python_type_to_schema(list)
    assert schema_bare_list == {"type": "array", "items": {"type": "string"}}

    schema_str = python_type_to_schema("int")
    assert schema_str == {"type": "integer"}


def test_parse_duration_seconds() -> None:
    import pytest

    from needle import parse_duration_seconds

    assert parse_duration_seconds("30s") == 30.0
    assert parse_duration_seconds("2m") == 120.0
    assert parse_duration_seconds("1h") == 3600.0
    assert parse_duration_seconds(15) == 15.0

    with pytest.raises(ValueError, match="positive"):
        parse_duration_seconds("0s")
    with pytest.raises(ValueError, match="Invalid"):
        parse_duration_seconds(True)


def test_cord_decorator_and_manifest() -> None:
    import pytest

    from needle import cord, reflect_cords

    class SensorYarn(Yarn):
        """Simulated sensor yarn with @cord."""

        @cord(schedule="30s", cooldown="5m", read=[devices.system.cpu])
        def check_battery(self, state: dict[str, Any]) -> dict[str, Any] | None:
            """Check battery level."""
            state["ticks"] = state.get("ticks", 0) + 1
            return {"topic": "battery.low", "level": "warn", "message": "Battery at 19%"}

    yarn = SensorYarn()
    cords = reflect_cords(yarn)
    assert len(cords) == 1
    assert cords[0].name == "check_battery"
    assert cords[0].schedule == 30.0
    assert cords[0].cooldown == 300.0
    assert any("/sys/devices/system/cpu" in p for p in cords[0].read)

    manifest = yarn.export_manifest()
    assert len(manifest["cords"]) == 1
    assert manifest["cords"][0]["name"] == "check_battery"
    assert manifest["cords"][0]["schedule"] == 30.0

    with pytest.raises(ValueError, match=r"at least 1\.0s"):

        @cord(schedule=0.2)
        def too_fast() -> None:
            return None

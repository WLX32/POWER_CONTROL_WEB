#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Host-side controller for the LAN H5 power-control page.

The controller intentionally runs on the host. It owns host-only operations
such as Docker, DISPLAY/xhost, host audio, reboot, and poweroff, while all
robot business commands are executed inside the configured business container.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


POWER_WEB_ROOT = Path(__file__).resolve().parent
WEB_LOG_DIR = Path(os.environ.get("ALPHABRAIN_POWER_WEB_LOG_DIR", str(POWER_WEB_ROOT / "logs")))
WEB_EXPORT_DIR = WEB_LOG_DIR / "exports"
WEB_BACKUP_DIR = WEB_LOG_DIR / "backups"
CONTAINER_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
RECENT_CONTAINER_LIMIT = 8


def resolve_settings_path() -> Path:
    override = os.environ.get("ALPHABRAIN_POWER_WEB_SETTINGS_PATH", "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / ".config" / "alphabrain" / "power_control_web" / "settings.json"


SETTINGS_PATH = resolve_settings_path()
LEGACY_SETTINGS_PATH = POWER_WEB_ROOT / "settings.json"


@dataclass
class PowerWebSettings:
    container_name: str = "tlibotos-test"
    container_repo_root: str = "/root/tlibotos"
    container_python: str = "python"
    log_dir: str = str(WEB_LOG_DIR)
    recent_container_names: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_container_name(name: str) -> str:
    normalized = str(name or "").strip()
    if not normalized:
        raise ValueError("容器名称不能为空")
    if not CONTAINER_NAME_PATTERN.fullmatch(normalized):
        raise ValueError("容器名称只能包含字母、数字、点、下划线和短横线，且必须以字母或数字开头")
    return normalized


def normalize_recent_container_names(names: list[Any], active_name: str = "") -> list[str]:
    unique_names: list[str] = []
    for raw_name in ([active_name] if active_name else []) + list(names or []):
        try:
            name = validate_container_name(raw_name)
        except ValueError:
            continue
        if name not in unique_names:
            unique_names.append(name)
        if len(unique_names) >= RECENT_CONTAINER_LIMIT:
            break
    return unique_names


def load_settings(path: Path = SETTINGS_PATH) -> PowerWebSettings:
    defaults = PowerWebSettings()
    source_path = path
    if not source_path.exists() and LEGACY_SETTINGS_PATH.exists():
        source_path = LEGACY_SETTINGS_PATH
    if not source_path.exists():
        return defaults
    try:
        raw = json.loads(source_path.read_text(encoding="utf-8"))
    except Exception:
        return defaults
    payload = defaults.to_dict()
    payload.update({key: value for key, value in raw.items() if key in payload})
    try:
        payload["container_name"] = validate_container_name(payload["container_name"])
    except ValueError:
        payload["container_name"] = defaults.container_name
    payload["recent_container_names"] = normalize_recent_container_names(
        payload.get("recent_container_names", []),
        payload["container_name"],
    )
    return PowerWebSettings(**payload)


def settings_file_exists(path: Path = SETTINGS_PATH) -> bool:
    return path.exists() or (not path.exists() and LEGACY_SETTINGS_PATH.exists())


def save_settings(settings: PowerWebSettings, path: Path = SETTINGS_PATH) -> PowerWebSettings:
    settings.container_name = validate_container_name(settings.container_name)
    settings.recent_container_names = normalize_recent_container_names(
        settings.recent_container_names,
        settings.container_name,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return settings


class LocalLogExporter:
    def __init__(self, log_dir: Path = WEB_LOG_DIR):
        self.log_dir = log_dir
        self.archive_dir = log_dir / "exports"
        self.archive_dir.mkdir(parents=True, exist_ok=True)

    def _iter_existing_files(self):
        if self.log_dir.exists():
            for path in self.log_dir.rglob("*"):
                if path.is_file() and self.archive_dir not in path.parents:
                    yield path
        extra_dirs = os.environ.get("ALPHABRAIN_POWER_WEB_EXTRA_LOG_DIRS", "")
        for item in extra_dirs.split(":"):
            item = item.strip()
            if not item:
                continue
            extra_root = Path(item)
            if not extra_root.exists():
                continue
            for path in extra_root.rglob("*"):
                if path.is_file():
                    yield path

    def export(self) -> dict[str, Any]:
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        archive_path = self.archive_dir / f"power_control_web_logs_{timestamp}.zip"
        files = list(dict.fromkeys(self._iter_existing_files()))
        try:
            with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for path in files:
                    try:
                        archive.write(path, path.relative_to(self.log_dir.parent))
                    except ValueError:
                        archive.write(path, path.name)
        except Exception as exc:
            return {
                "ok": False,
                "reason": "export_logs_failed",
                "message": f"导出日志包失败：{exc}",
            }
        return {
            "ok": True,
            "message": f"日志包导出完成：{archive_path}",
            "archive_path": str(archive_path),
            "archive_name": archive_path.name,
            "file_count": len(files),
        }


class SystemState:
    STANDBY = "待机"
    CHECKING = "检查中"
    STARTING = "启动中"
    RUNNING = "正常运行中"
    PARTIAL = "部分运行"
    STOPPING = "停止中"
    POWERING_OFF = "正在关机"
    RESTARTING = "正在重启"
    ERROR = "异常"


@dataclass(frozen=True)
class ModuleSpec:
    key: str
    label: str
    script_path: str
    process_pattern: str
    log_name: str
    stop_patterns: tuple[str, ...] = ()


MODULES = {
    "cerebellum": ModuleSpec(
        key="cerebellum",
        label="小脑",
        script_path="scripts/REF/ros_nodes.sh",
        # process_pattern="ros2 launch cerebrum",
        process_pattern="ros_nodes.sh",
        log_name="cerebellum.log",
        # stop_patterns=("ros2 launch cerebrum", "scripts/REF/ros_nodes.sh"),
        stop_patterns=("scripts/REF/ros_nodes.sh", "TlibotOS.launch.py", "tl_driver_cpp"),
    ),
    "brain": ModuleSpec(
        key="brain",
        label="大脑",
        script_path="scripts/REF/behavior.sh",
        process_pattern="construct_behavior_from_config.py",
        log_name="brain.log",
        stop_patterns=("construct_behavior_from_config.py", "scripts/REF/behavior.sh"),
    ),
}


@dataclass(frozen=True)
class TuningActionSpec:
    key: str
    label: str
    device_id: str
    device_label: str
    group_id: str
    group_label: str
    file_relative_path: str
    node_name: str
    parameter_name: str = "approach_distance"
    parameter_type: str = "xyz_matrix"
    parameter_occurrence: int = 1
    value_count: int = 3
    description: str = ""
    value_min: float = -2.0
    value_max: float = 2.0
    current_pose_arm: str = ""
    row_groups: tuple[dict[str, Any], ...] = ()


TUNING_AXES = (
    {"key": "x", "label": "x", "description": "x+ 深，x- 浅", "unit": "m"},
    {"key": "y", "label": "y", "description": "y+ 左，y- 右", "unit": "m"},
    {"key": "z", "label": "z", "description": "z+ 上，z- 下", "unit": "m"},
)
JOINT_VALUE_META = tuple(
    {"key": f"j{index}", "label": f"J{index}", "description": f"第 {index} 轴关节角", "unit": "deg"}
    for index in range(1, 8)
)
SCALAR_VALUE_META = ({"key": "value", "label": "值", "description": "单值参数", "unit": ""},)
TUNING_VALUE_MIN = -2.0
TUNING_VALUE_MAX = 2.0
# COFFEE_ARM_YAML = "configs/behavior/COFFEE/ARM.yaml"
COFFEE_ARM_YAML = "configs/behavior/TL-ARM.yaml"
ICECREAM_ARM_YAML = COFFEE_ARM_YAML
# COFFEE_PIPELINE_YAML = "configs/behavior/COFFEE/PIPELINE.yaml"
# COFFEE_INTERFACES_YAML = "configs/behavior/COFFEE/INTERFACES.yaml"
# ROBOT_PROFILE_YAML = "configs/calib/Robot2_Alpha/robot_profile.yaml"
COFFEE_PIPELINE_YAML = "configs/behavior/TL-PIPLINE.yaml"
COFFEE_INTERFACES_YAML = "configs/behavior/INTERFACES.yaml"
ROBOT_PROFILE_YAML = "configs/calib/Tlibot-W2/robot_profile.yaml"
HTTP_BRIDGE_PY = "src/behaviors/behaviors/http_bridge.py"
COFFEE_BEHAVIOR_SH = "scripts/REF/behavior.sh"
COFFEE_ROS_NODES_SH = "scripts/REF/ros_nodes.sh"
CONFIG_BACKUP_RELATIVE_PATHS = {
    "ros-domain": (COFFEE_BEHAVIOR_SH, COFFEE_ROS_NODES_SH),
    "behavior-tree": (COFFEE_PIPELINE_YAML,),
    "robot": (COFFEE_PIPELINE_YAML,),
    "camera": (ROBOT_PROFILE_YAML,),
    "coffee-drinks": (HTTP_BRIDGE_PY,),
    "coffee-machine": (COFFEE_PIPELINE_YAML, COFFEE_INTERFACES_YAML),
}
COFFEE_BUTTON_ROW_GROUPS = (
    {"key": "americano", "label": "美式", "start": 0, "count": 4},
    {"key": "espresso", "label": "意式", "start": 4, "count": 4},
    {"key": "hot_milk", "label": "热牛奶", "start": 8, "count": 4},
    {"key": "latte", "label": "拿铁", "start": 12, "count": 4},
    {"key": "cappuccino", "label": "卡布奇诺", "start": 16, "count": 4},
    {"key": "macchiato", "label": "玛奇朵", "start": 20, "count": 4},
    {"key": "iced_latte", "label": "冰拿铁", "start": 24, "count": 4},
    {"key": "iced_milk", "label": "冰牛奶", "start": 28, "count": 4},
    {"key": "iced_americano", "label": "冰美式", "start": 32, "count": 4},
    {"key": "iced_macchiato", "label": "冰玛奇朵", "start": 36, "count": 4},
    {"key": "hot_water", "label": "热水", "start": 40, "count": 4},
    {"key": "water", "label": "水", "start": 44, "count": 4},
)


def tuning_action(
    *,
    key: str,
    label: str,
    device_id: str,
    device_label: str,
    group_id: str,
    group_label: str,
    file_relative_path: str,
    node_name: str,
    parameter_name: str = "approach_distance",
    parameter_type: str = "xyz_matrix",
    parameter_occurrence: int = 1,
    value_count: int = 3,
    description: str = "",
    value_min: float = TUNING_VALUE_MIN,
    value_max: float = TUNING_VALUE_MAX,
    current_pose_arm: str = "",
    row_groups: tuple[dict[str, Any], ...] = (),
) -> TuningActionSpec:
    return TuningActionSpec(
        key=key,
        label=label,
        device_id=device_id,
        device_label=device_label,
        group_id=group_id,
        group_label=group_label,
        file_relative_path=file_relative_path,
        node_name=node_name,
        parameter_name=parameter_name,
        parameter_type=parameter_type,
        parameter_occurrence=parameter_occurrence,
        value_count=value_count,
        description=description,
        value_min=value_min,
        value_max=value_max,
        current_pose_arm=current_pose_arm,
        row_groups=row_groups,
    )


TUNING_MODULES = {
    "coffee": {
        "id": "coffee",
        "label": "咖啡机",
        "groups": {
            "cup": {
                "id": "cup",
                "label": "取杯准备",
                "actions": [
                    tuning_action(
                        key="cup_popper_press_b",
                        label="取杯器按键动作（按键）",
                        device_id="coffee",
                        device_label="咖啡机",
                        group_id="cup",
                        group_label="取杯准备",
                        file_relative_path=COFFEE_ARM_YAML,
                        node_name="move_left_arm_to_press_cup_popper_button_B",
                    ),
                    tuning_action(
                        key="cup_fetch_pre_back_b",
                        label="取杯器左手动作（抓杯前回退）",
                        device_id="coffee",
                        device_label="咖啡机",
                        group_id="cup",
                        group_label="取杯准备",
                        file_relative_path=COFFEE_ARM_YAML,
                        node_name="move_left_arm_back_open_then_fetch_cup_from_cup_popper_B",
                        parameter_occurrence=1,
                        description="RobotB 当前流程中的组合取杯节点，第一个 approach_distance。",
                    ),
                    tuning_action(
                        key="cup_fetch_b",
                        label="取杯器左手动作（抓杯）",
                        device_id="coffee",
                        device_label="咖啡机",
                        group_id="cup",
                        group_label="取杯准备",
                        file_relative_path=COFFEE_ARM_YAML,
                        node_name="move_left_arm_back_open_then_fetch_cup_from_cup_popper_B",
                        parameter_occurrence=2,
                        description="RobotB 当前流程中的组合取杯节点，第二个 approach_distance。",
                    ),
                    tuning_action(
                        key="cup_fetch_back_b",
                        label="取杯器左手动作（抓杯返回）",
                        device_id="coffee",
                        device_label="咖啡机",
                        group_id="cup",
                        group_label="取杯准备",
                        file_relative_path=COFFEE_ARM_YAML,
                        node_name="move_left_arm_back_from_cup_popper",
                        parameter_name="left",
                        description="按回退段 pose 读取和写入。",
                    ),
                ],
            },
            "machine": {
                "id": "machine",
                "label": "咖啡制作",
                "actions": [
                    tuning_action(
                        key="coffee_place_cup_b",
                        label="咖啡机左手动作（放杯子）",
                        device_id="coffee",
                        device_label="咖啡机",
                        group_id="machine",
                        group_label="咖啡制作",
                        file_relative_path=COFFEE_ARM_YAML,
                        node_name="move_left_arm_to_place_cup_B",
                    ),
                    tuning_action(
                        key="coffee_press_button_b",
                        label="咖啡机右手动作（按键/回撤）",
                        device_id="coffee",
                        device_label="咖啡机",
                        group_id="machine",
                        group_label="咖啡制作",
                        file_relative_path=COFFEE_ARM_YAML,
                        node_name="move_left_arm_back_from_coffee_machine_B_with_right_hands_press",
                        description="RobotB 当前流程中的右手按键与左手回撤组合节点，包含多种饮品的多组坐标。",
                        row_groups=COFFEE_BUTTON_ROW_GROUPS,
                    ),
                    tuning_action(
                        key="coffee_fetch_cup_b",
                        label="咖啡机左手动作（抓杯）",
                        device_id="coffee",
                        device_label="咖啡机",
                        group_id="machine",
                        group_label="咖啡制作",
                        file_relative_path=COFFEE_ARM_YAML,
                        node_name="move_left_arm_to_fetch_cup_with_coffee_B",
                    ),
                ],
            },
            "delivery": {
                "id": "delivery",
                "label": "出餐交付",
                "actions": [
                    tuning_action(
                        key="coffee_pre_send_meal_b",
                        label="左手送餐预备位",
                        device_id="coffee",
                        device_label="咖啡机",
                        group_id="delivery",
                        group_label="出餐交付",
                        file_relative_path=COFFEE_ARM_YAML,
                        node_name="move_left_arm_to_pre_send_meal_B",
                        parameter_name="left",
                        parameter_type="joint_list",
                        value_count=7,
                        value_min=-180.0,
                        value_max=180.0,
                        current_pose_arm="left",
                    ),
                    tuning_action(
                        key="coffee_send_meal_back_b",
                        label="送餐返回",
                        device_id="coffee",
                        device_label="咖啡机",
                        group_id="delivery",
                        group_label="出餐交付",
                        file_relative_path=COFFEE_ARM_YAML,
                        node_name="move_left_arm_back_from_send_meal",
                        parameter_name="left",
                    ),
                ],
            },
        },
    },
    "ice_cream": {
        "id": "ice_cream",
        "label": "冰淇淋机",
        "groups": {
            "cup": {
                "id": "cup",
                "label": "取杯准备",
                "actions": [
                    tuning_action(
                        key="ice_cup_popper_press_c",
                        label="取杯器左手动作（按键）",
                        device_id="ice_cream",
                        device_label="冰淇淋机",
                        group_id="cup",
                        group_label="取杯准备",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="move_left_arm_to_press_cup_popper_button_C",
                    ),
                    tuning_action(
                        key="ice_cup_fetch_c",
                        label="左手动作去抓杯",
                        device_id="ice_cream",
                        device_label="冰淇淋机",
                        group_id="cup",
                        group_label="取杯准备",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="move_left_arm_back_open_then_fetch_cup_from_cup_popper_C",
                        parameter_occurrence=2,
                        description="RobotC 当前流程中的组合取杯节点，第二个 approach_distance。",
                    ),
                    tuning_action(
                        key="ice_cup_fetch_pre_back_c",
                        label="抓杯前回退",
                        device_id="ice_cream",
                        device_label="冰淇淋机",
                        group_id="cup",
                        group_label="取杯准备",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="move_left_arm_back_open_then_fetch_cup_from_cup_popper_C",
                        parameter_occurrence=1,
                        description="RobotC 当前流程中的组合取杯节点，第一个 approach_distance。",
                    ),
                    tuning_action(
                        key="ice_cup_fetch_back_c",
                        label="抓杯返回",
                        device_id="ice_cream",
                        device_label="冰淇淋机",
                        group_id="cup",
                        group_label="取杯准备",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="move_left_arm_back_from_cup_popper",
                        parameter_name="left",
                    ),
                ],
            },
            "machine": {
                "id": "machine",
                "label": "冰淇淋制作",
                "actions": [
                    tuning_action(
                        key="ice_pre_pull_left_c",
                        label="左手预备放置位置",
                        device_id="ice_cream",
                        device_label="冰淇淋机",
                        group_id="machine",
                        group_label="冰淇淋制作",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="two_arm_pre_pull_icecream_handle",
                        parameter_occurrence=1,
                        description="two_arm_pre_pull_icecream_handle 中第一个 move_by_perception3d。",
                    ),
                    tuning_action(
                        key="ice_pre_pull_right_c",
                        label="右手拉杆放置位置",
                        device_id="ice_cream",
                        device_label="冰淇淋机",
                        group_id="machine",
                        group_label="冰淇淋制作",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="two_arm_pre_pull_icecream_handle",
                        parameter_occurrence=2,
                        description="two_arm_pre_pull_icecream_handle 中第二个 move_by_perception3d。",
                    ),
                    tuning_action(
                        key="ice_left_revolutions_c",
                        label="左手转圈圈数",
                        device_id="ice_cream",
                        device_label="冰淇淋机",
                        group_id="machine",
                        group_label="冰淇淋制作",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="move_with_arc",
                        parameter_name="num_revolutions",
                        parameter_type="scalar",
                        value_count=1,
                        value_min=1.0,
                        value_max=8.0,
                    ),
                    tuning_action(
                        key="ice_break_up_c",
                        label="左手上顶断冰淇淋距离",
                        device_id="ice_cream",
                        device_label="冰淇淋机",
                        group_id="machine",
                        group_label="冰淇淋制作",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="move_with_arc_back",
                        parameter_name="left",
                        parameter_occurrence=1,
                        description="move_with_arc_back 中上移动作 pose。",
                    ),
                    tuning_action(
                        key="ice_break_down_c",
                        label="左手下压断冰淇淋距离",
                        device_id="ice_cream",
                        device_label="冰淇淋机",
                        group_id="machine",
                        group_label="冰淇淋制作",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="move_with_arc_back",
                        parameter_name="left",
                        parameter_occurrence=2,
                        description="move_with_arc_back 中下移动作 pose。",
                    ),
                ],
            },
            "delivery": {
                "id": "delivery",
                "label": "出餐交付",
                "actions": [
                    tuning_action(
                        key="ice_pre_send_meal_c",
                        label="送餐预备位",
                        device_id="ice_cream",
                        device_label="冰淇淋机",
                        group_id="delivery",
                        group_label="出餐交付",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="move_left_arm_to_pre_send_meal_C",
                        parameter_name="left",
                        parameter_type="joint_list",
                        value_count=7,
                        value_min=-180.0,
                        value_max=180.0,
                        current_pose_arm="left",
                    ),
                    tuning_action(
                        key="ice_send_meal_back_c",
                        label="送餐返回",
                        device_id="ice_cream",
                        device_label="冰淇淋机",
                        group_id="delivery",
                        group_label="出餐交付",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="move_left_arm_back_from_send_meal_C",
                        parameter_name="left",
                    ),
                ],
            },
        },
    },
    "new_ice_cream": {
        "id": "new_ice_cream",
        "label": "新冰淇淋机",
        "groups": {
            "cup": {
                "id": "cup",
                "label": "取杯准备",
                "actions": [
                    tuning_action(
                        key="new_ice_cup_popper_press_d",
                        label="取杯器左手动作（按键）",
                        device_id="new_ice_cream",
                        device_label="新冰淇淋机",
                        group_id="cup",
                        group_label="取杯准备",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="move_left_arm_to_press_cup_popper_button_D",
                    ),
                    tuning_action(
                        key="new_ice_cup_popper_back_d",
                        label="取杯器按键动作（返回）",
                        device_id="new_ice_cream",
                        device_label="新冰淇淋机",
                        group_id="cup",
                        group_label="取杯准备",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="move_left_arm_to_press_cup_popper_button_back_C",
                    ),
                    tuning_action(
                        key="new_ice_cup_fetch_pre_back_d",
                        label="抓杯前回退",
                        device_id="new_ice_cream",
                        device_label="新冰淇淋机",
                        group_id="cup",
                        group_label="取杯准备",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="move_left_arm_back_open_then_fetch_cup_from_cup_popper_D",
                        parameter_occurrence=1,
                    ),
                    tuning_action(
                        key="new_ice_cup_fetch_d",
                        label="左手动作去抓杯",
                        device_id="new_ice_cream",
                        device_label="新冰淇淋机",
                        group_id="cup",
                        group_label="取杯准备",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="move_left_arm_back_open_then_fetch_cup_from_cup_popper_D",
                        parameter_occurrence=2,
                    ),
                    tuning_action(
                        key="new_ice_cup_fetch_back_d",
                        label="抓杯返回",
                        device_id="new_ice_cream",
                        device_label="新冰淇淋机",
                        group_id="cup",
                        group_label="取杯准备",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="move_left_arm_back_from_cup_popper",
                        parameter_name="left",
                    ),
                ],
            },
            "machine": {
                "id": "machine",
                "label": "冰淇淋制作",
                "actions": [
                    tuning_action(
                        key="new_ice_pre_pull_left_d",
                        label="左手预备放置位置",
                        device_id="new_ice_cream",
                        device_label="新冰淇淋机",
                        group_id="machine",
                        group_label="冰淇淋制作",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="two_arm_pre_pull_icecream_handle_B",
                        parameter_occurrence=1,
                    ),
                    tuning_action(
                        key="new_ice_pre_pull_right_d",
                        label="右手拉杆放置位置",
                        device_id="new_ice_cream",
                        device_label="新冰淇淋机",
                        group_id="machine",
                        group_label="冰淇淋制作",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="two_arm_pre_pull_icecream_handle_B",
                        parameter_occurrence=2,
                    ),
                    tuning_action(
                        key="new_ice_left_revolutions_d",
                        label="左手转圈圈数",
                        device_id="new_ice_cream",
                        device_label="新冰淇淋机",
                        group_id="machine",
                        group_label="冰淇淋制作",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="move_with_arc_B",
                        parameter_name="num_revolutions",
                        parameter_type="scalar",
                        value_count=1,
                        value_min=1.0,
                        value_max=8.0,
                    ),
                    tuning_action(
                        key="new_ice_break_up_d",
                        label="左手上顶断冰淇淋距离",
                        device_id="new_ice_cream",
                        device_label="新冰淇淋机",
                        group_id="machine",
                        group_label="冰淇淋制作",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="move_with_arc_back_B",
                        parameter_name="left",
                        parameter_occurrence=1,
                    ),
                    tuning_action(
                        key="new_ice_break_down_d",
                        label="左手下压断冰淇淋距离",
                        device_id="new_ice_cream",
                        device_label="新冰淇淋机",
                        group_id="machine",
                        group_label="冰淇淋制作",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="move_with_arc_back_B",
                        parameter_name="left",
                        parameter_occurrence=2,
                    ),
                ],
            },
            "delivery": {
                "id": "delivery",
                "label": "出餐交付",
                "actions": [
                    tuning_action(
                        key="new_ice_pre_send_meal_d",
                        label="送餐预备位",
                        device_id="new_ice_cream",
                        device_label="新冰淇淋机",
                        group_id="delivery",
                        group_label="出餐交付",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="move_left_arm_to_pre_send_meal_C",
                        parameter_name="left",
                        parameter_type="joint_list",
                        value_count=7,
                        value_min=-180.0,
                        value_max=180.0,
                        current_pose_arm="left",
                    ),
                    tuning_action(
                        key="new_ice_send_meal_back_d",
                        label="送餐返回",
                        device_id="new_ice_cream",
                        device_label="新冰淇淋机",
                        group_id="delivery",
                        group_label="出餐交付",
                        file_relative_path=ICECREAM_ARM_YAML,
                        node_name="move_left_arm_back_from_send_meal_C",
                        parameter_name="left",
                    ),
                ],
            },
        },
    },
    "beer": {
        "id": "beer",
        "label": "啤酒机",
        "groups": {
            "cup": {
                "id": "cup",
                "label": "取杯准备",
                "actions": [
                    tuning_action(
                        key="beer_cup_popper_press_e",
                        label="取杯器左手动作（按键）",
                        device_id="beer",
                        device_label="啤酒机",
                        group_id="cup",
                        group_label="取杯准备",
                        file_relative_path=COFFEE_ARM_YAML,
                        node_name="move_left_arm_to_press_cup_popper_button_E",
                    ),
                    tuning_action(
                        key="beer_cup_popper_back_e",
                        label="取杯器按键动作（返回）",
                        device_id="beer",
                        device_label="啤酒机",
                        group_id="cup",
                        group_label="取杯准备",
                        file_relative_path=COFFEE_ARM_YAML,
                        node_name="move_left_arm_to_press_cup_popper_button_back_C",
                    ),
                    tuning_action(
                        key="beer_cup_fetch_e",
                        label="左手动作去抓杯",
                        device_id="beer",
                        device_label="啤酒机",
                        group_id="cup",
                        group_label="取杯准备",
                        file_relative_path=COFFEE_ARM_YAML,
                        node_name="move_left_arm_to_fetch_cup_from_cup_popper_E",
                    ),
                    tuning_action(
                        key="beer_cup_fetch_back_e",
                        label="抓杯返回",
                        device_id="beer",
                        device_label="啤酒机",
                        group_id="cup",
                        group_label="取杯准备",
                        file_relative_path=COFFEE_ARM_YAML,
                        node_name="move_left_arm_back_from_cup_popper_E",
                        parameter_name="left",
                    ),
                ],
            },
            "machine": {
                "id": "machine",
                "label": "啤酒出杯",
                "actions": [
                    tuning_action(
                        key="beer_pre_pull_left_e",
                        label="左手拉杆预备位置",
                        device_id="beer",
                        device_label="啤酒机",
                        group_id="machine",
                        group_label="啤酒出杯",
                        file_relative_path=COFFEE_ARM_YAML,
                        node_name="two_arm_pre_pull_beer_machine_handle_E",
                        parameter_occurrence=1,
                    ),
                    tuning_action(
                        key="beer_pre_pull_right_e",
                        label="右手拉杆预备位置",
                        device_id="beer",
                        device_label="啤酒机",
                        group_id="machine",
                        group_label="啤酒出杯",
                        file_relative_path=COFFEE_ARM_YAML,
                        node_name="two_arm_pre_pull_beer_machine_handle_E",
                        parameter_occurrence=2,
                    ),
                    tuning_action(
                        key="beer_return_right_e",
                        label="右手出酒后回收",
                        device_id="beer",
                        device_label="啤酒机",
                        group_id="machine",
                        group_label="啤酒出杯",
                        file_relative_path=COFFEE_ARM_YAML,
                        node_name="arm_return_after_beer",
                        parameter_name="right",
                        parameter_occurrence=2,
                        parameter_type="joint_list",
                        value_count=7,
                        value_min=-180.0,
                        value_max=180.0,
                        current_pose_arm="right",
                    ),
                    tuning_action(
                        key="beer_return_left_e",
                        label="左手出酒后回收",
                        device_id="beer",
                        device_label="啤酒机",
                        group_id="machine",
                        group_label="啤酒出杯",
                        file_relative_path=COFFEE_ARM_YAML,
                        node_name="arm_return_after_beer",
                        parameter_name="left",
                        parameter_occurrence=2,
                        parameter_type="joint_list",
                        value_count=7,
                        value_min=-180.0,
                        value_max=180.0,
                        current_pose_arm="left",
                    ),
                ],
            },
            "delivery": {
                "id": "delivery",
                "label": "出餐交付",
                "actions": [
                    tuning_action(
                        key="beer_pre_send_meal_e",
                        label="送餐预备位",
                        device_id="beer",
                        device_label="啤酒机",
                        group_id="delivery",
                        group_label="出餐交付",
                        file_relative_path=COFFEE_ARM_YAML,
                        node_name="move_left_arm_to_pre_send_meal_C",
                        parameter_name="left",
                        parameter_type="joint_list",
                        value_count=7,
                        value_min=-180.0,
                        value_max=180.0,
                        current_pose_arm="left",
                    ),
                    tuning_action(
                        key="beer_send_meal_back_e",
                        label="送餐返回",
                        device_id="beer",
                        device_label="啤酒机",
                        group_id="delivery",
                        group_label="出餐交付",
                        file_relative_path=COFFEE_ARM_YAML,
                        node_name="move_left_arm_back_from_send_meal_C",
                        parameter_name="left",
                    ),
                ],
            },
        },
    },
}
TUNING_ACTIONS = {
    action.key: action
    for module in TUNING_MODULES.values()
    for group in module["groups"].values()
    for action in group["actions"]
}

RESIDUAL_PROCESS_PATTERNS = (
    "ros2",
    "arm",
    "torso",
    "head",
    "chassis",
    "perception",
    "Perception3D",
    "aiui",
    "camera",
    "tf",
    "reco",
    "coffee_machine",
    "dual",
    "arm_torso",
    "arm_control_bot1s",
    "arm_torso_plan_rosnode",
    "dual_rm_plan_and_control_rosnode",
    "dual_arm_plan_and_control_rosnode",
    "torso_control_rosnode",
    "aiui_bridge_node",
    "tf_dict_broadcaster",
)
RESIDUAL_PROCESS_PATTERN = "|".join(RESIDUAL_PROCESS_PATTERNS)
PRE_SHUTDOWN_RELEASE_SCRIPT = "tools/arm_tools/pre_shutdown_release.py"
PRE_SHUTDOWN_RELEASE_ACTION = "move_arm_to_shutdown_release_B"
PRE_SHUTDOWN_RELEASE_WAIT_SECONDS = 20
PRE_SHUTDOWN_RELEASE_COMMAND_TIMEOUT_SECONDS = 30
PRE_SHUTDOWN_COMPETING_PLAN_PATTERNS = ("arm_torso_plan_rosnode",)
PRE_SHUTDOWN_ARM_STATUS_NAMES = ("arm_status", "arm_torso_status")
PRE_SHUTDOWN_ACTIVE_TASK_STATUSES = ("initialise", "running")
PRE_SHUTDOWN_IDLE_WAIT_SECONDS = 20.0
PRE_SHUTDOWN_IDLE_POLL_INTERVAL_SECONDS = 0.5
HANDEYE_CEREBELLUM_LOG = "/tmp/handeye_cerebellum.log"
HANDEYE_BRAIN_LOG = "/tmp/calib_output.log"
HANDEYE_REPORT_JSON = "/tmp/handeye_qc_report.json"
HANDEYE_CEREBELLUM_PATTERN = "tools/tf_infos/handeye_calibration.sh"
HANDEYE_CEREBELLUM_LAUNCH_PATTERN = "configs/behavior/HANDEYE_CALIBRATION/PIPELINE.yaml"
HANDEYE_BRAIN_PATTERN = "tools/tf_infos/handeye_calibrator.py"
HANDEYE_PROCESS_MARKERS = (
    HANDEYE_CEREBELLUM_PATTERN,
    HANDEYE_CEREBELLUM_LAUNCH_PATTERN,
    HANDEYE_BRAIN_PATTERN,
    "HANDEYE_CALIBRATION",
)
HANDEYE_LOG_TARGETS = {
    "cerebellum": HANDEYE_CEREBELLUM_LOG,
    "brain": HANDEYE_BRAIN_LOG,
    "report": HANDEYE_REPORT_JSON,
}


def now_text() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def tail_lines(path: Path, line_count: int) -> list[str]:
    if not path.exists() or not path.is_file():
        return []
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()[-line_count:]
    except Exception:
        return []


def output_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def completed_payload(result: subprocess.CompletedProcess, *, ok_codes=(0,), default_message="") -> dict[str, Any]:
    ok = result.returncode in ok_codes
    stdout = output_text(result.stdout).strip()
    stderr = output_text(result.stderr).strip()
    message = stderr or stdout or default_message
    return {
        "ok": ok,
        "returncode": result.returncode,
        "message": message,
        "stdout": stdout,
        "stderr": stderr,
    }


class HostPowerWebController:
    STARTUP_TIMEOUT_SECONDS = 30.0
    SHUTDOWN_TIMEOUT_SECONDS = 15.0
    FINAL_FORCE_CLEANUP_WAIT_SECONDS = 2.0
    POLL_INTERVAL_SECONDS = 0.25
    FAST_TIMEOUT_SECONDS = 3.0
    PROCESS_PROBE_TIMEOUT_SECONDS = 10.0
    COMMAND_TIMEOUT_SECONDS = 12.0
    FINAL_STARTUP_VERIFY_TIMEOUT_SECONDS = 45.0
    FINAL_STARTUP_VERIFY_INTERVAL_SECONDS = 1.0
    FINAL_STARTUP_VERIFY_REQUIRED_CONSECUTIVE_SUCCESSES = 2
    STANDARD_COMMAND_DIRS = ("/usr/local/sbin", "/usr/local/bin", "/usr/sbin", "/usr/bin", "/sbin", "/bin")
    HOST_COMMAND_ENV_VARS = {
        "docker": "ALPHABRAIN_DOCKER_BIN",
        "xhost": "ALPHABRAIN_XHOST_BIN",
        "systemctl": "ALPHABRAIN_SYSTEMCTL_BIN",
        "pactl": "ALPHABRAIN_PACTL_BIN",
        "pulseaudio": "ALPHABRAIN_PULSEAUDIO_BIN",
    }

    def __init__(self):
        WEB_LOG_DIR.mkdir(parents=True, exist_ok=True)
        WEB_EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        WEB_BACKUP_DIR.mkdir(parents=True, exist_ok=True)

        self._lock = threading.RLock()
        self._action_lock = threading.Lock()
        self._busy_action = ""
        self._state = SystemState.STANDBY
        self._runtime_started_at: float | None = None
        self._last_result: dict[str, Any] | None = None
        self._host_audio_restore_needed = False
        self._host_audio_restore_context = ""

        self.settings = load_settings()
        if settings_file_exists():
            self.container_name = self.settings.container_name
            self.container_repo_root = self.settings.container_repo_root
            self.container_python = self.settings.container_python
        else:
            self.container_name = os.environ.get("ALPHABRAIN_CONTAINER_NAME", self.settings.container_name)
            self.container_repo_root = os.environ.get("ALPHABRAIN_CONTAINER_REPO_ROOT", self.settings.container_repo_root)
            self.container_python = os.environ.get("ALPHABRAIN_CONTAINER_PYTHON", self.settings.container_python)
            self.settings.container_name = self.container_name
            self.settings.container_repo_root = self.container_repo_root
            self.settings.container_python = self.container_python
        self.settings.recent_container_names = normalize_recent_container_names(
            self.settings.recent_container_names,
            self.container_name,
        )
        self.log_exporter = LocalLogExporter(WEB_LOG_DIR)
        self.event_log_path = WEB_LOG_DIR / "control_events.jsonl"
        self.log("控制服务已启动", action="service.start")

    def backup_batch_id(self) -> str:
        return f"{time.strftime('%Y%m%d_%H%M%S')}_{int((time.time() % 1) * 1000):03d}"

    def safe_backup_name(self, value: str) -> str:
        return re.sub(r"[^A-Za-z0-9_.-]", "_", value.strip() or "unknown")

    def safe_relative_backup_path(self, relative_path: str) -> Path:
        parts = []
        for part in str(relative_path).replace("\\", "/").split("/"):
            if not part or part in {".", ".."}:
                continue
            parts.append(self.safe_backup_name(part))
        return Path(*parts) if parts else Path("unknown")

    def container_relative_backup_path(self, container_file_path: str, relative_path: str = "") -> str:
        if relative_path:
            return relative_path
        normalized_file = str(container_file_path)
        normalized_repo = self.container_repo_root.rstrip("/")
        prefix = normalized_repo + "/"
        if normalized_file.startswith(prefix):
            return normalized_file[len(prefix):]
        return normalized_file.lstrip("/") or Path(normalized_file).name

    def host_relative_backup_path(self, host_file_path: str, relative_path: str = "") -> str:
        if relative_path:
            return relative_path
        host_path = Path(host_file_path)
        host_repo_root = self.tuning_host_repo_root()
        if host_repo_root:
            try:
                return host_path.relative_to(Path(host_repo_root)).as_posix()
            except ValueError:
                pass
        return host_path.name

    def backup_container_file(self, container_file_path: str, *, relative_path: str = "", batch_id: str = "") -> dict[str, Any]:
        batch = batch_id or self.backup_batch_id()
        rel = self.safe_relative_backup_path(self.container_relative_backup_path(container_file_path, relative_path))
        safe_container = self.safe_backup_name(self.container_name)
        backup_path = WEB_BACKUP_DIR / batch / safe_container / rel
        backup_path.parent.mkdir(parents=True, exist_ok=True)
        result = self.run_host_command(
            ["docker", "cp", f"{self.container_name}:{container_file_path}", str(backup_path)],
            timeout=20,
        )
        ok = result.returncode == 0
        payload = {
            "ok": ok,
            "backend": "container",
            "source_path": container_file_path,
            "backup_path": str(backup_path),
            "returncode": result.returncode,
            "message": "配置文件已备份到宿主机 logs/backups" if ok else result.stderr.strip() or result.stdout.strip() or "容器文件备份失败",
        }
        if not ok:
            payload["reason"] = "backup_failed"
        return payload

    def backup_host_file(self, host_file_path: str, *, relative_path: str = "", batch_id: str = "") -> dict[str, Any]:
        batch = batch_id or self.backup_batch_id()
        rel = self.safe_relative_backup_path(self.host_relative_backup_path(host_file_path, relative_path))
        backup_path = WEB_BACKUP_DIR / batch / "host" / rel
        backup_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copy2(host_file_path, backup_path)
        except OSError as exc:
            return {
                "ok": False,
                "backend": "host",
                "reason": "backup_failed",
                "source_path": host_file_path,
                "backup_path": str(backup_path),
                "message": f"宿主机文件备份失败：{exc}",
            }
        return {
            "ok": True,
            "backend": "host",
            "source_path": host_file_path,
            "backup_path": str(backup_path),
            "message": "配置文件已备份到宿主机 logs/backups",
        }

    def backup_write_target(self, *, backend: str, file_path: str, relative_path: str = "", batch_id: str = "") -> dict[str, Any]:
        if backend == "container":
            return self.backup_container_file(file_path, relative_path=relative_path, batch_id=batch_id)
        if backend == "host":
            return self.backup_host_file(file_path, relative_path=relative_path, batch_id=batch_id)
        return {"ok": False, "reason": "backup_failed", "message": f"未知备份目标：{backend}"}

    def backup_container_relative_files(self, relative_paths: tuple[str, ...], *, batch_id: str = "") -> dict[str, Any]:
        batch = batch_id or self.backup_batch_id()
        steps = []
        for relative_path in relative_paths:
            container_path = f"{self.container_repo_root.rstrip('/')}/{relative_path.lstrip('/')}"
            step = self.backup_container_file(container_path, relative_path=relative_path, batch_id=batch)
            steps.append(step)
            if not step.get("ok"):
                return {
                    "ok": False,
                    "reason": step.get("reason") or "backup_failed",
                    "message": step.get("message") or "配置文件备份失败",
                    "backup_paths": [item.get("backup_path", "") for item in steps if item.get("ok")],
                    "steps": steps,
                }
        return {
            "ok": True,
            "message": "配置文件已备份到宿主机 logs/backups",
            "backup_paths": [item["backup_path"] for item in steps],
            "steps": steps,
        }

    def backup_current_settings_file(self, *, batch_id: str = "") -> dict[str, Any]:
        if SETTINGS_PATH.exists():
            settings_path = SETTINGS_PATH
        elif LEGACY_SETTINGS_PATH.exists():
            settings_path = LEGACY_SETTINGS_PATH
        else:
            return {
                "ok": True,
                "message": "当前没有旧配置文件需要备份",
                "backup_paths": [],
                "steps": [],
            }

        try:
            relative_path = settings_path.relative_to(POWER_WEB_ROOT).as_posix()
        except ValueError:
            relative_path = settings_path.name
        step = self.backup_host_file(str(settings_path), relative_path=relative_path, batch_id=batch_id)
        if not step.get("ok"):
            return {
                "ok": False,
                "reason": step.get("reason") or "backup_failed",
                "message": step.get("message") or "配置文件备份失败",
                "backup_paths": [],
                "steps": [step],
            }
        return {
            "ok": True,
            "message": "配置文件已备份到宿主机 logs/backups",
            "backup_paths": [step["backup_path"]],
            "steps": [step],
        }

    def log(self, message: str, *, level: str = "info", action: str = "", **extra) -> dict[str, Any]:
        entry = {
            "timestamp": now_text(),
            "level": level,
            "source": "host",
            "action": action,
            "message": message,
        }
        entry.update({key: value for key, value in extra.items() if value not in (None, "", [])})
        try:
            with self.event_log_path.open("a", encoding="utf-8") as file_obj:
                file_obj.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            pass
        return entry

    def set_state(self, state: str):
        with self._lock:
            self._state = state
            if state in {
                SystemState.CHECKING,
                SystemState.STARTING,
                SystemState.RUNNING,
                SystemState.PARTIAL,
                SystemState.STOPPING,
            } and self._runtime_started_at is None:
                self._runtime_started_at = time.monotonic()
            if state == SystemState.STANDBY:
                self._runtime_started_at = None

    def action_context(self, action: str):
        controller = self

        class _ActionContext:
            def __enter__(self_inner):
                if not controller._action_lock.acquire(blocking=False):
                    raise RuntimeError(f"当前正在执行 {controller._busy_action or '其他操作'}，请稍候")
                with controller._lock:
                    controller._busy_action = action
                return self_inner

            def __exit__(self_inner, exc_type, exc, tb):
                with controller._lock:
                    controller._busy_action = ""
                controller._action_lock.release()
                return False

        return _ActionContext()

    def run(self, command, *, timeout: float | None = None, shell: bool = False, env: dict[str, str] | None = None):
        try:
            return subprocess.run(
                command,
                shell=shell,
                capture_output=True,
                text=True,
                timeout=timeout or self.COMMAND_TIMEOUT_SECONDS,
                executable="/bin/bash" if shell else None,
                env=env,
            )
        except FileNotFoundError as exc:
            return subprocess.CompletedProcess(command, 127, "", str(exc))
        except subprocess.TimeoutExpired as exc:
            return subprocess.CompletedProcess(
                command,
                124,
                output_text(exc.stdout),
                output_text(exc.stderr) or "命令超时",
            )
        except Exception as exc:
            return subprocess.CompletedProcess(command, 1, "", str(exc))

    def resolve_host_command(self, command_name: str) -> str | None:
        override_env = self.HOST_COMMAND_ENV_VARS.get(command_name, "")
        override = os.environ.get(override_env, "").strip() if override_env else ""
        if override and Path(override).is_file() and os.access(override, os.X_OK):
            return override

        found = shutil.which(command_name)
        if found:
            return found

        for root in self.STANDARD_COMMAND_DIRS:
            candidate = Path(root) / command_name
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate)
        return None

    def missing_host_command_message(self, command_name: str) -> str:
        return (
            f"宿主机未找到 {command_name} 命令；"
            "请确认控制服务运行在真实宿主机上，且 PATH 包含 "
            "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
        )

    def run_host_command(
        self,
        command: list[str],
        *,
        timeout: float | None = None,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess:
        executable = self.resolve_host_command(command[0])
        if executable is None:
            return subprocess.CompletedProcess(command, 127, "", self.missing_host_command_message(command[0]))
        return self.run([executable, *command[1:]], timeout=timeout, env=env)

    def docker_available(self) -> bool:
        return self.resolve_host_command("docker") is not None

    def list_host_containers(self) -> dict[str, Any]:
        docker_bin = self.resolve_host_command("docker")
        if docker_bin is None:
            return {
                "ok": False,
                "reason": "docker_unavailable",
                "message": self.missing_host_command_message("docker"),
                "containers": [],
            }
        result = self.run(
            [docker_bin, "ps", "-a", "--format", "{{.Names}}\t{{.State}}\t{{.Status}}\t{{.Image}}"],
            timeout=self.FAST_TIMEOUT_SECONDS,
        )
        if result.returncode != 0:
            return {
                "ok": False,
                "reason": "docker_error",
                "message": result.stderr.strip() or result.stdout.strip() or "docker ps 执行失败",
                "containers": [],
            }

        containers = []
        for line in (result.stdout or "").splitlines():
            line = line.strip()
            if not line:
                continue
            name, state, status, image = (line.split("\t", 3) + ["", "", "", ""])[:4]
            containers.append(
                {
                    "name": name,
                    "state": state,
                    "status": status,
                    "image": image,
                    "running": state == "running",
                    "selected": name == self.container_name,
                }
            )
        containers.sort(key=lambda item: (not item["running"], item["name"]))
        return {"ok": True, "containers": containers, "selected": self.container_name}

    def inspect_container_runtime(self, container_name: str | None = None) -> dict[str, Any]:
        name = validate_container_name(container_name or self.container_name)
        docker_bin = self.resolve_host_command("docker")
        if docker_bin is None:
            return {
                "ok": False,
                "exists": False,
                "running": False,
                "state": "docker_unavailable",
                "reason": "docker_unavailable",
                "container_name": name,
                "message": self.missing_host_command_message("docker"),
            }
        result = self.run(
            [docker_bin, "inspect", "--type", "container", name],
            timeout=self.FAST_TIMEOUT_SECONDS,
        )
        inspect_output = (result.stderr or "") + "\n" + (result.stdout or "")
        if result.returncode != 0 and (
            "No such object" in inspect_output
            or "No such container" in inspect_output
        ):
            return {
                "ok": True,
                "exists": False,
                "running": False,
                "state": "container_missing",
                "status": "missing",
                "reason": "container_not_found",
                "container_name": name,
                "message": f"容器 {name} 不存在",
            }
        if result.returncode != 0:
            return {
                "ok": False,
                "exists": False,
                "running": False,
                "state": "docker_error",
                "reason": "docker_error",
                "container_name": name,
                "message": result.stderr.strip() or result.stdout.strip() or "docker inspect 执行失败",
            }

        try:
            inspected = json.loads(result.stdout or "[]")
            container = inspected[0] if inspected else {}
            state_payload = container.get("State") or {}
        except Exception as exc:
            return {
                "ok": False,
                "exists": False,
                "running": False,
                "state": "docker_error",
                "reason": "docker_error",
                "container_name": name,
                "message": f"解析容器状态失败：{exc}",
            }

        running = bool(state_payload.get("Running"))
        status = str(state_payload.get("Status") or ("running" if running else "stopped"))
        return {
            "ok": True,
            "exists": True,
            "running": running,
            "state": "container_running" if running else "container_stopped",
            "status": status,
            "container_name": name,
            "image": str((container.get("Config") or {}).get("Image") or ""),
            "message": "",
            "reason": "",
        }

    def probe_container_runtime(self) -> dict[str, Any]:
        return self.inspect_container_runtime()

    def ensure_container_running(self) -> dict[str, Any]:
        probe = self.probe_container_runtime()
        if not probe.get("ok"):
            return probe
        if not probe.get("exists", True):
            return {
                "ok": False,
                "reason": "container_not_found",
                "message": probe.get("message") or f"容器 {self.container_name} 不存在",
            }
        if probe.get("running"):
            return {"ok": True, "message": f"容器 {self.container_name} 已运行"}
        result = self.run_host_command(["docker", "start", self.container_name], timeout=20)
        ok = result.returncode == 0
        if ok:
            self.log(f"容器已启动：{self.container_name}", action="docker.start")
        return {
            "ok": ok,
            "message": result.stderr.strip() or result.stdout.strip() or (f"容器 {self.container_name} 启动完成" if ok else "容器启动失败"),
            "reason": "" if ok else "docker_start_failed",
        }

    def docker_exec_bash(self, command: str, *, timeout: float | None = None) -> subprocess.CompletedProcess:
        docker_bin = self.resolve_host_command("docker")
        if docker_bin is None:
            return subprocess.CompletedProcess(["docker", "exec", self.container_name], 127, "", self.missing_host_command_message("docker"))
        docker_command = [docker_bin, "exec"]
        display = os.environ.get("DISPLAY")
        if display:
            docker_command.extend(["-e", f"DISPLAY={display}"])
        docker_command.extend(["-e", "QT_X11_NO_MITSHM=1", self.container_name, "bash", "-lc", command])
        return self.run(docker_command, timeout=timeout or self.COMMAND_TIMEOUT_SECONDS)

    def container_bootstrap(self, inner_command: str) -> str:
        repo = shlex.quote(self.container_repo_root)
        return (
            "set -e; "
            f"cd {repo}; "
            "if [ ! -f /opt/ros/humble/setup.bash ]; then "
            "echo '错误: 未找到 ROS Humble 环境 /opt/ros/humble/setup.bash'; exit 1; "
            "fi; "
            "source /opt/ros/humble/setup.bash; "
            "if [ ! -f install/setup.bash ]; then "
            "echo '错误: 未找到工作区环境 install/setup.bash'; exit 1; "
            "fi; "
            "source install/setup.bash; "
            f"{inner_command}"
        )

    def parse_json_output(self, result: subprocess.CompletedProcess) -> dict[str, Any]:
        stdout = (result.stdout or "").strip()
        for line in reversed(stdout.splitlines()):
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
                if isinstance(payload, dict):
                    payload.setdefault("stdout", stdout)
                    payload.setdefault("stderr", (result.stderr or "").strip())
                    return payload
            except json.JSONDecodeError:
                continue
        return completed_payload(result, ok_codes=(0,), default_message="命令未返回 JSON")

    def tuning_action_spec(self, action: str) -> TuningActionSpec:
        if action not in TUNING_ACTIONS:
            raise ValueError(f"未知调参动作：{action}")
        return TUNING_ACTIONS[action]

    def tuning_group_action_spec(self, module_id: str, group_id: str, action: str) -> TuningActionSpec:
        spec = self.tuning_action_spec(action)
        if spec.device_id != module_id or spec.group_id != group_id:
            raise ValueError("动作不属于指定设备或流程阶段")
        return spec

    def tuning_container_file_path(self, spec: TuningActionSpec) -> str:
        return f"{self.container_repo_root.rstrip('/')}/{spec.file_relative_path.lstrip('/')}"

    def tuning_host_repo_root(self) -> str:
        override = (
            os.environ.get("ALPHABRAIN_HOST_REPO_ROOT", "").strip()
            or os.environ.get("ALPHABRAIN_POWER_WEB_HOST_REPO_ROOT", "").strip()
        )
        if override:
            return str(Path(override).expanduser())

        sibling_repo = POWER_WEB_ROOT.parent / "AlphaBrainSystem"
        if sibling_repo.exists():
            return str(sibling_repo)
        return ""

    def tuning_host_file_path(self, spec: TuningActionSpec) -> str:
        host_repo_root = self.tuning_host_repo_root()
        if not host_repo_root:
            return ""
        return str(Path(host_repo_root) / spec.file_relative_path)

    def current_pose_arm_side(self, spec: TuningActionSpec) -> str:
        if spec.current_pose_arm in {"left", "right"}:
            return spec.current_pose_arm
        if spec.parameter_name in {"left", "right"}:
            return spec.parameter_name
        return "left"

    def tuning_unit(self, spec: TuningActionSpec) -> str:
        if spec.parameter_type == "joint_list":
            return "deg"
        if spec.parameter_type == "scalar":
            return ""
        return "m"

    def tuning_coordinate(self, spec: TuningActionSpec) -> str:
        if spec.parameter_type == "joint_list":
            return "机械臂关节角"
        if spec.parameter_type == "scalar":
            return "单值参数"
        return "机器人 ego 坐标系"

    def tuning_value_meta(self, spec: TuningActionSpec) -> list[dict[str, str]]:
        if spec.parameter_type == "joint_list":
            return [dict(item) for item in JOINT_VALUE_META[:spec.value_count]]
        if spec.parameter_type == "scalar":
            meta = dict(SCALAR_VALUE_META[0])
            if spec.parameter_name == "num_revolutions":
                meta["description"] = "转圈圈数"
            return [meta]
        return [dict(item) for item in TUNING_AXES[:spec.value_count]]

    def tuning_parameter_help(self, spec: TuningActionSpec) -> str:
        if spec.parameter_type == "joint_list":
            return "读取并写入 7 个关节角，单位 deg；可用当前手臂姿态填入后再保存。"
        if spec.parameter_type == "scalar":
            return "单个数值参数，请按页面显示范围填写。"
        return "x/y/z 为机器人 ego 坐标系偏移，单位 m；x+ 深、x- 浅，y+ 左、y- 右，z+ 上、z- 下。"

    def tuning_action_payload(self, spec: TuningActionSpec) -> dict[str, Any]:
        container_file_path = self.tuning_container_file_path(spec)
        host_file_path = self.tuning_host_file_path(spec)
        value_descriptions = self.tuning_value_meta(spec)
        unit = self.tuning_unit(spec)
        return {
            "id": spec.key,
            "label": spec.label,
            "device_id": spec.device_id,
            "device_label": spec.device_label,
            "group_id": spec.group_id,
            "group_label": spec.group_label,
            "group": spec.group_label,
            "file_path": container_file_path,
            "container_file_path": container_file_path,
            "host_file_path": host_file_path,
            "node_name": spec.node_name,
            "parameter_name": spec.parameter_name,
            "parameter_type": spec.parameter_type,
            "parameter_occurrence": spec.parameter_occurrence,
            "value_count": spec.value_count,
            "axes": list(TUNING_AXES),
            "unit": unit,
            "coordinate": self.tuning_coordinate(spec),
            "description": spec.description,
            "parameter_help": self.tuning_parameter_help(spec),
            "value_labels": [item["label"] for item in value_descriptions],
            "value_descriptions": value_descriptions,
            "current_pose_supported": spec.parameter_type == "joint_list",
            "current_pose_arm": self.current_pose_arm_side(spec) if spec.parameter_type == "joint_list" else "",
            "value_min": spec.value_min,
            "value_max": spec.value_max,
            "row_groups": [dict(item) for item in spec.row_groups],
        }

    def tuning_actions(self) -> dict[str, Any]:
        return {
            "ok": True,
            "actions": [self.tuning_action_payload(spec) for spec in TUNING_ACTIONS.values()],
            "modules": self.tuning_modules_payload(),
            "value_min": TUNING_VALUE_MIN,
            "value_max": TUNING_VALUE_MAX,
        }

    def tuning_modules_payload(self) -> list[dict[str, Any]]:
        modules = []
        for module in TUNING_MODULES.values():
            groups = []
            for group in module["groups"].values():
                groups.append(
                    {
                        "id": group["id"],
                        "label": group["label"],
                        "actions": [self.tuning_action_payload(action) for action in group["actions"]],
                    }
                )
            modules.append({"id": module["id"], "label": module["label"], "groups": groups})
        return modules

    def tuning_module_payload(self, module_id: str) -> dict[str, Any] | None:
        module = TUNING_MODULES.get(module_id)
        if not module:
            return None
        return {"id": module["id"], "label": module["label"], "groups": [
            {
                "id": group["id"],
                "label": group["label"],
                "actions": [self.tuning_action_payload(action) for action in group["actions"]],
            }
            for group in module["groups"].values()
        ]}

    def tuning_group_payload(self, module_id: str, group_id: str) -> dict[str, Any] | None:
        module = TUNING_MODULES.get(module_id)
        if not module:
            return None
        group = module["groups"].get(group_id)
        if not group:
            return None
        return {
            "id": group["id"],
            "label": group["label"],
            "actions": [self.tuning_action_payload(action) for action in group["actions"]],
        }

    def tuning_modules(self) -> dict[str, Any]:
        return {"ok": True, "modules": self.tuning_modules_payload()}

    def tuning_group_actions(self, module_id: str, group_id: str) -> dict[str, Any]:
        group = self.tuning_group_payload(module_id, group_id)
        if group is None:
            return {"ok": False, "reason": "invalid_request", "message": "未知设备或流程阶段"}
        return {"ok": True, "module_id": module_id, "group": group, "actions": group["actions"]}

    def resolve_tuning_target(self, spec: TuningActionSpec) -> dict[str, Any]:
        probe = self.probe_container_runtime()
        if probe.get("ok") and probe.get("running"):
            return {
                "ok": True,
                "backend": "container",
                "file_path": self.tuning_container_file_path(spec),
                "message": "使用运行中的业务容器配置文件",
                "probe": probe,
            }

        host_file_path = self.tuning_host_file_path(spec)
        if host_file_path and Path(host_file_path).is_file():
            return {
                "ok": True,
                "backend": "host",
                "file_path": host_file_path,
                "message": "Docker 不可用或容器未运行，已使用宿主机本地 AlphaBrainSystem 配置文件",
                "probe": probe,
            }

        if not probe.get("ok"):
            return probe
        return {"ok": False, "reason": "container_not_running", "message": f"容器 {self.container_name} 未运行"}

    def validate_tuning_values(self, values: Any) -> list[float]:
        if not isinstance(values, list) or len(values) != 3:
            raise ValueError("调参值必须包含 x、y、z 三个数字")
        normalized = []
        for index, raw_value in enumerate(values):
            try:
                value = float(raw_value)
            except (TypeError, ValueError) as exc:
                axis = TUNING_AXES[index]["label"]
                raise ValueError(f"{axis} 必须是数字") from exc
            if value < TUNING_VALUE_MIN or value > TUNING_VALUE_MAX:
                axis = TUNING_AXES[index]["label"]
                raise ValueError(f"{axis} 超出允许范围 {TUNING_VALUE_MIN} ~ {TUNING_VALUE_MAX}")
            normalized.append(value)
        return normalized

    def validate_tuning_payload_values(self, spec: TuningActionSpec, payload: dict[str, Any]) -> Any:
        raw_values = payload.get("rows", payload.get("values"))
        if spec.parameter_type == "scalar":
            if isinstance(raw_values, list):
                if not raw_values:
                    raise ValueError("调参值不能为空")
                raw_value = raw_values[0][0] if isinstance(raw_values[0], list) and raw_values[0] else raw_values[0]
            else:
                raw_value = raw_values
            try:
                value = float(raw_value)
            except (TypeError, ValueError) as exc:
                raise ValueError("调参值必须是数字") from exc
            if value < spec.value_min or value > spec.value_max:
                raise ValueError(f"调参值超出允许范围 {spec.value_min} ~ {spec.value_max}")
            return [value]

        if not isinstance(raw_values, list) or not raw_values:
            raise ValueError("调参值不能为空")

        if all(isinstance(item, (int, float, str)) for item in raw_values):
            rows = [raw_values]
        else:
            rows = raw_values

        normalized_rows = []
        for row_index, row in enumerate(rows, start=1):
            if not isinstance(row, list) or len(row) != spec.value_count:
                raise ValueError(f"第 {row_index} 行必须包含 {spec.value_count} 个数字")
            normalized_row = []
            for value_index, raw_value in enumerate(row):
                try:
                    value = float(raw_value)
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"第 {row_index} 行第 {value_index + 1} 个值必须是数字") from exc
                if value < spec.value_min or value > spec.value_max:
                    raise ValueError(
                        f"第 {row_index} 行第 {value_index + 1} 个值超出允许范围 {spec.value_min} ~ {spec.value_max}"
                    )
                normalized_row.append(value)
            normalized_rows.append(normalized_row)
        return normalized_rows

    def container_tuning_script(self) -> str:
        return r'''
import ast
import json
import os
import re
import shutil
import sys
import time


def emit(payload):
    print(json.dumps(payload, ensure_ascii=False))


def fail(reason, message):
    emit({"ok": False, "reason": reason, "message": message})
    sys.exit(1)


def split_comment(text):
    in_single = False
    in_double = False
    for index, char in enumerate(text):
        if char == "'" and not in_double:
            in_single = not in_single
        elif char == '"' and not in_single:
            in_double = not in_double
        elif char == "#" and not in_single and not in_double:
            return text[:index].rstrip(), text[index:].rstrip()
    return text.rstrip(), ""


def parse_key(line):
    if not line.strip() or line.lstrip().startswith("#"):
        return None
    if line.lstrip().startswith("-"):
        return None
    match = re.match(r"^(\s*)([^:#]+?)\s*:(.*)$", line.rstrip("\n"))
    if not match:
        return None
    key = match.group(2).strip()
    if (key.startswith('"') and key.endswith('"')) or (key.startswith("'") and key.endswith("'")):
        key = key[1:-1]
    return {
        "indent": len(match.group(1)),
        "key": key,
        "value": match.group(3),
        "prefix": match.group(1),
    }


def number_text(value):
    text = f"{float(value):.6f}".rstrip("0").rstrip(".")
    return text if text and text != "-0" else "0"


def parse_number(raw):
    text = split_comment(str(raw).strip())[0].strip().rstrip(",")
    try:
        return float(text)
    except ValueError:
        try:
            return float(ast.literal_eval(text))
        except Exception as exc:
            raise ValueError(f"不是有效数字：{raw}") from exc


def numeric_sequences(value, required_count):
    sequences = []
    if isinstance(value, (list, tuple)):
        if len(value) >= required_count and all(isinstance(item, (int, float)) for item in value[:required_count]):
            sequences.append([float(item) for item in value])
        for item in value:
            sequences.extend(numeric_sequences(item, required_count))
    return sequences


def parse_inline_values(raw, required_count):
    body, comment = split_comment(raw)
    text = body.strip()
    if not text:
        return None, comment
    if text.startswith("[") and "]" not in text:
        return None, comment
    if text.startswith("[") and "]" in text:
        text = text[: text.rfind("]") + 1]
        try:
            values = ast.literal_eval(text)
        except Exception as exc:
            raise ValueError(f"无法解析行内数组：{raw}") from exc
        if not isinstance(values, (list, tuple)):
            raise ValueError(f"不是数组：{raw}")
        found = numeric_sequences(values, required_count)
        if not found:
            raise ValueError(f"未找到三元坐标数组：{raw}")
        return found, comment
    if "," in text:
        values = [parse_number(item) for item in text.split(",") if item.strip()]
        return [values], comment
    return [[parse_number(text)]], comment


def parse_vector_line(raw, required_count):
    body, _comment = split_comment(raw)
    text = body.strip()
    if not text:
        return None
    if "[" not in text or "]" not in text:
        return None
    text = text[text.find("[") : text.rfind("]") + 1]
    try:
        values = ast.literal_eval(text)
    except Exception:
        return None
    found = numeric_sequences(values, required_count)
    return found[0] if found else None


def find_node(lines, node_name):
    for index, line in enumerate(lines):
        item = parse_key(line)
        if item and item["key"] == node_name:
            node_indent = item["indent"]
            end = len(lines)
            for candidate in range(index + 1, len(lines)):
                next_item = parse_key(lines[candidate])
                if next_item and next_item["indent"] <= node_indent:
                    end = candidate
                    break
            return index, end, node_indent
    fail("node_not_found", f"未找到动作节点：{node_name}")


def find_parameter(lines, start, end, node_indent, parameter, occurrence):
    seen = 0
    for index in range(start + 1, end):
        item = parse_key(lines[index])
        if item and item["indent"] > node_indent and item["key"] == parameter:
            seen += 1
            if seen == occurrence:
                return index, item
    fail("parameter_not_found", f"节点中未找到第 {occurrence} 个参数：{parameter}")


def read_scalar(parameter_item):
    values, comment = parse_inline_values(parameter_item["value"], 1)
    if not values or not values[0]:
        fail("invalid_parameter", f"{parameter_item['key']} 不是有效数字")
    return {
        "style": "scalar",
        "values": [values[0][0]],
        "rows": [[values[0][0]]],
        "comment": comment,
        "refs": [{"index": None, "values": [values[0][0]]}],
    }


def read_rows(lines, parameter_index, parameter_item, parameter_end, required_count):
    inline_values, inline_comment = parse_inline_values(parameter_item["value"], required_count)
    if inline_values is not None:
        return {
            "style": "inline",
            "values": inline_values[0][:required_count],
            "rows": [row[:required_count] for row in inline_values],
            "all_values": inline_values,
            "comment": inline_comment,
            "refs": [{"index": parameter_index, "values": inline_values[0]}],
        }

    refs = []
    parameter_indent = parameter_item["indent"]
    for index in range(parameter_index + 1, parameter_end):
        line = lines[index]
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent <= parameter_indent:
            break
        stripped = line.strip()
        parsed_vector = parse_vector_line(stripped, required_count)
        if parsed_vector is not None and len(parsed_vector) >= required_count:
            refs.append({"index": index, "values": parsed_vector})

    if not refs:
        fail("invalid_parameter", f"{parameter_item['key']} 至少需要 {required_count} 个数值")
    rows = [ref["values"][:required_count] for ref in refs]
    return {
        "style": "vector_lines",
        "values": rows[0],
        "rows": rows,
        "all_values": [ref["values"] for ref in refs],
        "comment": "",
        "refs": refs,
    }


def replace_inline(line, new_values, old_values):
    raw_line = line.rstrip("\n")
    body, comment = split_comment(raw_line)
    prefix = body.split(":", 1)[0]
    merged = list(new_values) + list(old_values[len(new_values):])
    suffix = (" " + comment) if comment else ""
    return f"{prefix}: [{', '.join(number_text(item) for item in merged)}]{suffix}\n"


def line_prefix(raw_line):
    body, comment = split_comment(raw_line)
    indent = raw_line[: len(raw_line) - len(raw_line.lstrip(" "))]
    body_stripped = body[len(indent):].strip()
    bracket_index = body_stripped.find("[")
    prefix = body_stripped[:bracket_index] if bracket_index >= 0 else body_stripped
    if not prefix:
        prefix = "- " if body_stripped.startswith("-") else ""
    if prefix and not prefix.endswith(" "):
        prefix += " "
    return indent, prefix, comment, body.rstrip().endswith(",")


def replace_vector_line(lines, index, new_values, old_values):
    raw_line = lines[index].rstrip("\n")
    indent, prefix, comment, has_comma = line_prefix(raw_line)
    suffix_comma = "," if has_comma else ""
    suffix_comment = (" " + comment) if comment else ""
    merged = list(new_values) + list(old_values[len(new_values):])
    lines[index] = f"{indent}{prefix}[{', '.join(number_text(item) for item in merged)}]{suffix_comma}{suffix_comment}\n"


def replace_scalar(line, new_value):
    raw_line = line.rstrip("\n")
    body, comment = split_comment(raw_line)
    prefix = body.split(":", 1)[0]
    suffix_comment = (" " + comment) if comment else ""
    return f"{prefix}: {number_text(new_value)}{suffix_comment}\n"


def normalize_rows(raw_values, required_count):
    if not isinstance(raw_values, list):
        fail("invalid_request", "写入值必须是数组")
    if raw_values and all(isinstance(item, (int, float)) for item in raw_values):
        if len(raw_values) != required_count:
            fail("invalid_request", f"写入值必须包含 {required_count} 个数字")
        return [[float(item) for item in raw_values]]
    rows = []
    for raw_row in raw_values:
        if not isinstance(raw_row, list) or len(raw_row) != required_count:
            fail("invalid_request", f"每一行必须包含 {required_count} 个数字")
        rows.append([float(item) for item in raw_row])
    return rows


def main():
    if len(sys.argv) < 8:
        fail("invalid_request", "参数不足")
    mode, file_path, node_name, parameter, required_count_text, parameter_type, occurrence_text = sys.argv[1:8]
    required_count = int(required_count_text)
    occurrence = max(1, int(occurrence_text))
    if not os.path.isfile(file_path):
        fail("file_not_found", f"文件不存在：{file_path}")

    with open(file_path, "r", encoding="utf-8") as file_obj:
        lines = file_obj.readlines()

    node_start, node_end, node_indent = find_node(lines, node_name)
    parameter_index, parameter_item = find_parameter(lines, node_start, node_end, node_indent, parameter, occurrence)
    if parameter_type == "scalar":
        current = read_scalar(parameter_item)
    else:
        current = read_rows(lines, parameter_index, parameter_item, node_end, required_count)

    if mode == "read":
        emit({
            "ok": True,
            "message": "参数读取完成",
            "values": current["values"],
            "rows": current["rows"],
            "all_values": current.get("all_values", current["rows"]),
            "style": current["style"],
        })
        return

    if mode != "write":
        fail("invalid_request", f"未知操作：{mode}")
    if len(sys.argv) < 9:
        fail("invalid_request", "缺少写入值")
    raw_values = json.loads(sys.argv[8])
    if parameter_type == "scalar":
        if isinstance(raw_values, list):
            if not raw_values:
                fail("invalid_request", "缺少写入值")
            new_scalar = float(raw_values[0])
        else:
            new_scalar = float(raw_values)
    else:
        new_rows = normalize_rows(raw_values, required_count)

    backup_path = ""

    if parameter_type == "scalar":
        lines[parameter_index] = replace_scalar(lines[parameter_index], new_scalar)
    elif current["style"] == "inline":
        lines[parameter_index] = replace_inline(lines[parameter_index], new_rows[0], current["refs"][0]["values"])
    else:
        if len(new_rows) not in {1, len(current["refs"])}:
            fail("invalid_request", f"写入行数必须为 1 或 {len(current['refs'])}")
        rows_to_write = new_rows if len(new_rows) == len(current["refs"]) else [new_rows[0]]
        for row_index, new_row in enumerate(rows_to_write):
            ref = current["refs"][row_index]
            replace_vector_line(lines, ref["index"], new_row, ref["values"])

    with open(file_path, "w", encoding="utf-8") as file_obj:
        file_obj.writelines(lines)

    with open(file_path, "r", encoding="utf-8") as file_obj:
        verified_lines = file_obj.readlines()
    node_start, node_end, node_indent = find_node(verified_lines, node_name)
    parameter_index, parameter_item = find_parameter(verified_lines, node_start, node_end, node_indent, parameter, occurrence)
    if parameter_type == "scalar":
        verified = read_scalar(parameter_item)
    else:
        verified = read_rows(verified_lines, parameter_index, parameter_item, node_end, required_count)
    emit({
        "ok": True,
        "message": "参数写入完成",
        "values": verified["values"],
        "rows": verified["rows"],
        "all_values": verified.get("all_values", verified["rows"]),
        "backup_path": backup_path,
        "style": verified["style"],
    })


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:
        fail("tuning_failed", str(exc))
'''

    def run_tuning_script(
        self,
        *,
        mode: str,
        spec: TuningActionSpec,
        backend: str,
        file_path: str,
        values: Any = None,
    ) -> dict[str, Any]:
        args = [
            mode,
            file_path,
            spec.node_name,
            spec.parameter_name,
            str(spec.value_count),
            spec.parameter_type,
            str(spec.parameter_occurrence),
        ]
        if values is not None:
            args.append(json.dumps(values, ensure_ascii=False))
        if backend == "container":
            command = " ".join([shlex.quote(self.container_python), "-c", shlex.quote(self.container_tuning_script()), *[shlex.quote(arg) for arg in args]])
            result = self.docker_exec_bash(command, timeout=15)
        else:
            result = self.run([sys.executable, "-c", self.container_tuning_script(), *args], timeout=15)
        payload = self.parse_json_output(result)
        if result.returncode != 0:
            payload["ok"] = False
            payload.setdefault("reason", "tuning_failed")
            payload["message"] = payload.get("message") or result.stderr.strip() or result.stdout.strip() or "调参命令执行失败"
        payload.update(self.tuning_action_payload(spec))
        payload["backend"] = backend
        payload["file_path"] = file_path
        payload["returncode"] = result.returncode
        if result.stderr:
            payload["stderr"] = result.stderr.strip()
        return payload

    def read_tuning_action(self, action: str) -> dict[str, Any]:
        if self._busy_action:
            return {"ok": False, "reason": "busy", "message": "当前正在执行流程，暂时不能调参"}
        try:
            spec = self.tuning_action_spec(action)
        except ValueError as exc:
            return {"ok": False, "reason": "invalid_request", "message": str(exc)}
        target = self.resolve_tuning_target(spec)
        if not target.get("ok"):
            return target
        payload = self.run_tuning_script(
            mode="read",
            spec=spec,
            backend=target["backend"],
            file_path=target["file_path"],
        )
        payload["target_message"] = target.get("message", "")
        self.log(
            payload.get("message") or "调参参数读取完成",
            level="info" if payload.get("ok") else "error",
            action="tuning.read",
            tuning_action=action,
            backend=target.get("backend", ""),
        )
        return payload

    def read_tuning_group_action(self, module_id: str, group_id: str, action: str) -> dict[str, Any]:
        try:
            self.tuning_group_action_spec(module_id, group_id, action)
        except ValueError as exc:
            return {"ok": False, "reason": "invalid_request", "message": str(exc)}
        return self.read_tuning_action(action)

    def parse_current_arm_pose_output(self, text: str, arm_side: str) -> list[float] | None:
        pattern = re.compile(r"关节角度\s*\(度\)\s*:\s*\[([^\]]+)\]")
        blocks = re.split(r"---\s*(LEFT|RIGHT)\s*机械臂\s*---", text, flags=re.IGNORECASE)
        candidates: list[str] = []
        if len(blocks) > 1:
            for index in range(1, len(blocks), 2):
                side = blocks[index].lower()
                body = blocks[index + 1] if index + 1 < len(blocks) else ""
                if side == arm_side:
                    candidates.append(body)
        candidates.append(text)
        for candidate in candidates:
            match = pattern.search(candidate)
            if not match:
                continue
            values = []
            for item in match.group(1).split(","):
                try:
                    values.append(float(item.strip()))
                except ValueError:
                    values = []
                    break
            if len(values) == 7:
                return values
        return None

    def read_current_arm_pose(self, action: str) -> dict[str, Any]:
        if self._busy_action:
            return {"ok": False, "reason": "busy", "message": "当前正在执行流程，暂时不能读取手臂姿态"}
        try:
            spec = self.tuning_action_spec(action)
        except ValueError as exc:
            return {"ok": False, "reason": "invalid_request", "message": str(exc)}
        if spec.parameter_type != "joint_list":
            return {"ok": False, "reason": "invalid_request", "message": "当前动作不是 7 关节值配置"}

        probe = self.probe_container_runtime()
        if not probe.get("ok") or not probe.get("running"):
            return {
                "ok": False,
                "reason": probe.get("reason") or "container_not_running",
                "message": probe.get("message") or f"容器 {self.container_name} 未运行",
            }

        arm_side = self.current_pose_arm_side(spec)
        inner = f"{shlex.quote(self.container_python)} tools/arm_tools/get_arm_pose.py --arm {shlex.quote(arm_side)}"
        result = self.docker_exec_bash(self.container_bootstrap(inner), timeout=30)
        stdout = output_text(result.stdout)
        stderr = output_text(result.stderr)
        payload = completed_payload(result, default_message="当前手臂关节值读取完成")
        payload.update(self.tuning_action_payload(spec))
        payload["arm_side"] = arm_side
        payload["raw_output"] = stdout.strip()
        payload["returncode"] = result.returncode
        if stderr.strip():
            payload["stderr"] = stderr.strip()
        if result.returncode != 0:
            payload["ok"] = False
            payload.setdefault("reason", "current_arm_pose_failed")
            payload["message"] = payload.get("message") or "当前手臂关节值读取失败"
            self.log(payload["message"], level="error", action="tuning.current-arm-pose", tuning_action=action)
            return payload

        values = self.parse_current_arm_pose_output(stdout, arm_side)
        if values is None:
            payload.update({
                "ok": False,
                "reason": "current_arm_pose_parse_failed",
                "message": "未能从 get_arm_pose.py 输出中解析 7 个关节值",
            })
            self.log(payload["message"], level="error", action="tuning.current-arm-pose", tuning_action=action)
            return payload

        payload.update({
            "ok": True,
            "message": f"已读取 {arm_side} 手臂当前 7 个关节值，请确认后再应用保存",
            "values": values,
            "rows": [values],
            "unit": "deg",
        })
        self.log(payload["message"], action="tuning.current-arm-pose", tuning_action=action, arm_side=arm_side)
        return payload

    def update_tuning_action(self, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        if self._busy_action:
            return {"ok": False, "reason": "busy", "message": "当前正在执行流程，暂时不能调参"}
        try:
            spec = self.tuning_action_spec(action)
            values = self.validate_tuning_payload_values(spec, payload)
        except ValueError as exc:
            return {"ok": False, "reason": "invalid_request", "message": str(exc)}

        try:
            with self.action_context(f"tuning-{action}"):
                target = self.resolve_tuning_target(spec)
                if not target.get("ok"):
                    return target
                backup = self.backup_write_target(
                    backend=target["backend"],
                    file_path=target["file_path"],
                    relative_path=spec.file_relative_path,
                )
                if not backup.get("ok"):
                    self._last_result = backup
                    self.log(
                        backup.get("message") or "调参写入前备份失败",
                        level="error",
                        action="tuning.backup",
                        tuning_action=action,
                        backend=target.get("backend", ""),
                        details=backup,
                    )
                    return backup
                result = self.run_tuning_script(
                    mode="write",
                    spec=spec,
                    backend=target["backend"],
                    file_path=target["file_path"],
                    values=values,
                )
                result["backup_path"] = backup.get("backup_path", "")
                result["backup_paths"] = [backup["backup_path"]] if backup.get("backup_path") else []
                result["target_message"] = target.get("message", "")
                self._last_result = result
                self.log(
                    result.get("message") or "调参参数写入完成",
                    level="info" if result.get("ok") else "error",
                    action="tuning.write",
                    tuning_action=action,
                    backend=target.get("backend", ""),
                    values=values,
                    backup_path=result.get("backup_path", ""),
                )
                return result
        except RuntimeError as exc:
            return {"ok": False, "reason": "busy", "message": str(exc)}

    def update_tuning_group_action(self, module_id: str, group_id: str, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            self.tuning_group_action_spec(module_id, group_id, action)
        except ValueError as exc:
            return {"ok": False, "reason": "invalid_request", "message": str(exc)}
        return self.update_tuning_action(action, payload)

    def container_config_script(self) -> str:
        return r'''
import json
import re
import shutil
import sys
import time
from pathlib import Path

import yaml

# PIPELINE_PATH = Path("configs/behavior/COFFEE/PIPELINE.yaml")
# INTERFACES_PATH = Path("configs/behavior/COFFEE/INTERFACES.yaml")
# ROBOT_PROFILE_PATH = Path("configs/calib/Robot2_Alpha/robot_profile.yaml")
PIPELINE_PATH = Path("configs/behavior/TL-PIPLINE.yaml")
INTERFACES_PATH = Path("configs/behavior/INTERFACES.yaml")
ROBOT_PROFILE_PATH = Path("configs/calib/Tlibot-W2/robot_profile.yaml")
HTTP_BRIDGE_PATH = Path("src/behaviors/behaviors/http_bridge.py")
ROS_DOMAIN_FILES = {
    "behavior": Path("scripts/REF/behavior.sh"),
    "ros_nodes": Path("scripts/REF/ros_nodes.sh"),
}
BEHAVIOR_TREE_OPTIONS = [
    {"id": "RobotB", "label": "B：咖啡全流程语音"},
    {"id": "RobotC", "label": "C：冰激凌全流程"},
    {"id": "RobotD", "label": "D：新冰激凌全流程"},
    {"id": "RobotE", "label": "E：啤酒机全流程"},
]
DRINK_KEYS = [
    "americano",
    "espresso",
    "hot_milk",
    "latte",
    "cappuccino",
    "macchiato",
    "iced_latte",
    "iced_milk",
    "iced_americano",
    "iced_macchiato",
    "hot_water",
    "water",
]


def emit(payload):
    print(json.dumps(payload, ensure_ascii=False))


def fail(reason, message, **extra):
    payload = {"ok": False, "reason": reason, "message": message}
    payload.update(extra)
    emit(payload)
    raise SystemExit(1)


def load_payload():
    if len(sys.argv) < 3 or not sys.argv[2]:
        return {}
    try:
        payload = json.loads(sys.argv[2])
    except json.JSONDecodeError as exc:
        fail("invalid_request", f"请求 JSON 无效：{exc}")
    if not isinstance(payload, dict):
        fail("invalid_request", "请求内容必须是对象")
    return payload


def read_text(path):
    if not path.is_file():
        fail("file_not_found", f"文件不存在：{path}")
    return path.read_text(encoding="utf-8")


def read_lines(path):
    if not path.is_file():
        fail("file_not_found", f"文件不存在：{path}")
    return path.read_text(encoding="utf-8").splitlines(keepends=True)


def load_yaml(path):
    try:
        return yaml.safe_load(read_text(path)) or {}
    except Exception as exc:
        fail("invalid_config", f"读取 YAML 失败：{path}: {exc}")


def backup_file(path, backups):
    return ""


def write_lines(path, lines, backups):
    backup_file(path, backups)
    path.write_text("".join(lines), encoding="utf-8")


def parse_ros_domain(path):
    text = read_text(path)
    pattern = re.compile(r"^\s*(?:export\s+)?ROS_DOMAIN_ID\s*=\s*[\"']?([^\"'\s#]+)", re.MULTILINE)
    match = pattern.search(text)
    return match.group(1) if match else ""


def read_ros_domains():
    values = {}
    for key, path in ROS_DOMAIN_FILES.items():
        values[key] = {
            "path": str(path),
            "value": parse_ros_domain(path),
        }
    unique_values = {item["value"] for item in values.values() if item["value"]}
    warning = ""
    if len(unique_values) > 1:
        warning = "behavior.sh 与 ros_nodes.sh 的 ROS_DOMAIN_ID 不一致"
    elif not unique_values:
        warning = "未读取到 ROS_DOMAIN_ID"
    values["warning"] = warning
    return values


def read_behavior_tree_config():
    pipeline = load_yaml(PIPELINE_PATH)
    active = str(pipeline.get("active_behavior_tree", "") or "")
    option_ids = {item["id"] for item in BEHAVIOR_TREE_OPTIONS}
    warning = "" if active in option_ids else f"当前行为树 {active or '--'} 不在可切换列表中"
    return {
        "file_path": str(PIPELINE_PATH),
        "active": active,
        "options": BEHAVIOR_TREE_OPTIONS,
        "warning": warning,
    }


def read_robot_config():
    pipeline = load_yaml(PIPELINE_PATH)
    bridge = ((pipeline.get("cerebrum") or {}).get("mqtt_order_bridge_Alpha") or {})
    return {
        "file_path": str(PIPELINE_PATH),
        "device_id": str(bridge.get("device_id", "")),
        "command_topic": str(bridge.get("command_topic", "")),
        "order_status_topic": str(bridge.get("order_status_topic", "")),
        "heartbeat_topic": str(bridge.get("heartbeat_topic", "")),
    }


def read_camera_config():
    profile = load_yaml(ROBOT_PROFILE_PATH)
    head = (((profile.get("cameras") or {}).get("head")) or {})
    return {
        "file_path": str(ROBOT_PROFILE_PATH),
        "head_serial_num": str(head.get("serial_num", "")),
    }


def read_drink_ids():
    text = read_text(HTTP_BRIDGE_PATH)
    drinks = {}
    for key in DRINK_KEYS:
        pattern = re.compile(rf"([\"']{re.escape(key)}[\"']\s*:\s*)(\d+)")
        match = pattern.search(text)
        drinks[key] = int(match.group(2)) if match else None
    return {
        "file_path": str(HTTP_BRIDGE_PATH),
        "drink_ids": drinks,
    }


def first_yaml_scalar(text, key):
    match = re.search(rf"^\s*{re.escape(key)}\s*:\s*[\"']?([^\"'\n#]+)", text, re.MULTILINE)
    return match.group(1).strip() if match else ""


def read_coffee_machine_config():
    pipeline = load_yaml(PIPELINE_PATH)
    parameters = (((pipeline.get("cerebellum") or {}).get("coffee_machine_api") or {}).get("parameters") or {})
    interfaces_text = read_text(INTERFACES_PATH)
    return {
        "pipeline_path": str(PIPELINE_PATH),
        "interfaces_path": str(INTERFACES_PATH),
        "sn": str(parameters.get("sn") or first_yaml_scalar(interfaces_text, "sn")),
        "base_url": first_yaml_scalar(interfaces_text, "base_url"),
    }


def read_all():
    return {
        "ok": True,
        "ros_domain": read_ros_domains(),
        "robot": read_robot_config(),
        "camera": read_camera_config(),
        "coffee_drinks": read_drink_ids(),
        "coffee_machine": read_coffee_machine_config(),
        "behavior_tree": read_behavior_tree_config(),
    }


def line_indent(line):
    return len(line) - len(line.lstrip(" "))


def scalar_line(indent, key, value, quote=True, comment=""):
    rendered = f'"{value}"' if quote else str(value)
    suffix = f" {comment.strip()}" if comment.strip() else ""
    return f"{' ' * indent}{key}: {rendered}{suffix}\n"


def trailing_comment(line):
    if "#" not in line:
        return ""
    return line[line.index("#"):].rstrip("\n")


def block_bounds(lines, block_key):
    pattern = re.compile(rf"^(\s*){re.escape(block_key)}\s*:\s*(?:#.*)?$")
    for index, line in enumerate(lines):
        match = pattern.match(line.rstrip("\n"))
        if not match:
            continue
        indent = len(match.group(1))
        end = len(lines)
        for cursor in range(index + 1, len(lines)):
            stripped = lines[cursor].strip()
            if stripped and line_indent(lines[cursor]) <= indent:
                end = cursor
                break
        return index, end, indent
    fail("invalid_config", f"未找到配置块：{block_key}")


def replace_scalar_in_block(lines, block_key, key, value, quote=True):
    start, end, _ = block_bounds(lines, block_key)
    pattern = re.compile(rf"^(\s*){re.escape(key)}\s*:")
    for index in range(start + 1, end):
        match = pattern.match(lines[index])
        if match:
            lines[index] = scalar_line(len(match.group(1)), key, value, quote=quote, comment=trailing_comment(lines[index]))
            return
    fail("invalid_config", f"配置块 {block_key} 中未找到字段：{key}")


def replace_head_camera_serial(lines, serial_num):
    cameras_start, cameras_end, cameras_indent = block_bounds(lines, "cameras")
    head_index = None
    for index in range(cameras_start + 1, cameras_end):
        if re.match(r"^\s*head\s*:\s*(?:#.*)?$", lines[index].rstrip("\n")):
            head_index = index
            break
    if head_index is None:
        fail("invalid_config", "未找到 cameras.head 配置")
    head_indent = line_indent(lines[head_index])
    head_end = cameras_end
    for cursor in range(head_index + 1, cameras_end):
        stripped = lines[cursor].strip()
        if stripped and line_indent(lines[cursor]) <= head_indent and line_indent(lines[cursor]) > cameras_indent:
            head_end = cursor
            break
    for index in range(head_index + 1, head_end):
        match = re.match(r"^(\s*)serial_num\s*:", lines[index])
        if match:
            lines[index] = scalar_line(len(match.group(1)), "serial_num", serial_num, quote=True, comment=trailing_comment(lines[index]))
            return
    fail("invalid_config", "未找到 cameras.head.serial_num")


def replace_all_scalar_keys(lines, keys_to_values):
    count = 0
    for index, line in enumerate(lines):
        for key, value in keys_to_values.items():
            match = re.match(rf"^(\s*){re.escape(key)}\s*:", line)
            if match:
                lines[index] = scalar_line(len(match.group(1)), key, value, quote=True, comment=trailing_comment(line))
                count += 1
                break
    return count


def replace_scalar_key_once(lines, key, value, quote=True):
    pattern = re.compile(rf"^(\s*){re.escape(key)}\s*:")
    for index, line in enumerate(lines):
        match = pattern.match(line)
        if match:
            lines[index] = scalar_line(len(match.group(1)), key, value, quote=quote, comment=trailing_comment(line))
            return
    fail("invalid_config", f"未找到配置字段：{key}")


def validate_ros_domain_id(value):
    normalized = str(value if value is not None else "").strip()
    if not re.fullmatch(r"\d+", normalized):
        fail("invalid_request", "ROS_DOMAIN_ID 必须是 0-232 的整数")
    number = int(normalized)
    if number < 0 or number > 232:
        fail("invalid_request", "ROS_DOMAIN_ID 必须在 0-232 范围内")
    return str(number)


def replace_ros_domain_id(lines, domain_id):
    pattern = re.compile(r"^(\s*)(export\s+)?ROS_DOMAIN_ID\s*=")
    for index, line in enumerate(lines):
        match = pattern.match(line)
        if match:
            prefix = match.group(1)
            export_prefix = match.group(2) or ""
            comment = trailing_comment(line)
            suffix = f" {comment}" if comment else ""
            lines[index] = f"{prefix}{export_prefix}ROS_DOMAIN_ID={domain_id}{suffix}\n"
            return
    fail("invalid_config", "未找到 ROS_DOMAIN_ID 配置行")


def validate_sn(value, label):
    normalized = str(value or "").strip()
    if not normalized:
        fail("invalid_request", f"{label}不能为空")
    if not re.fullmatch(r"[A-Za-z0-9_.:-]+", normalized):
        fail("invalid_request", f"{label}只能包含字母、数字、点、下划线、短横线和冒号")
    return normalized


def update_ros_domain(payload):
    domain_id = validate_ros_domain_id(
        payload.get("ros_domain_id")
        or payload.get("domain_id")
        or payload.get("value")
        or payload.get("ros_domain")
    )
    backups = {}
    for path in ROS_DOMAIN_FILES.values():
        lines = read_lines(path)
        replace_ros_domain_id(lines, domain_id)
        write_lines(path, lines, backups)
    result = read_all()
    result.update({"message": "ROS_DOMAIN_ID 已更新，请重启业务程序后生效", "backup_paths": list(backups.values())})
    return result


def update_behavior_tree(payload):
    active = str(payload.get("active") or payload.get("active_behavior_tree") or payload.get("behavior_tree") or "").strip()
    allowed = {item["id"] for item in BEHAVIOR_TREE_OPTIONS}
    if active not in allowed:
        fail("invalid_request", "行为树只能选择 RobotB、RobotC、RobotD 或 RobotE")
    lines = read_lines(PIPELINE_PATH)
    backups = {}
    replace_scalar_key_once(lines, "active_behavior_tree", active, quote=True)
    write_lines(PIPELINE_PATH, lines, backups)
    result = read_all()
    result.update({"message": "行为树已切换，请重启业务程序后生效", "backup_paths": list(backups.values())})
    return result


def update_robot(payload):
    robot_sn = validate_sn(payload.get("robot_sn") or payload.get("device_id"), "机器人 SN")
    lines = read_lines(PIPELINE_PATH)
    topic_prefix = f"robots/{robot_sn}"
    replace_scalar_in_block(lines, "mqtt_order_bridge_Alpha", "device_id", robot_sn)
    replace_scalar_in_block(lines, "mqtt_order_bridge_Alpha", "command_topic", f"{topic_prefix}/command/v1")
    replace_scalar_in_block(lines, "mqtt_order_bridge_Alpha", "order_status_topic", f"{topic_prefix}/order_status/v1")
    replace_scalar_in_block(lines, "mqtt_order_bridge_Alpha", "heartbeat_topic", f"{topic_prefix}/heartbeat")
    backups = {}
    write_lines(PIPELINE_PATH, lines, backups)
    result = read_all()
    result.update({"message": "机器人 SN / MQTT 配置已更新", "backup_paths": list(backups.values())})
    return result


def update_camera(payload):
    serial_num = validate_sn(payload.get("head_serial_num") or payload.get("camera_sn"), "相机 SN")
    lines = read_lines(ROBOT_PROFILE_PATH)
    replace_head_camera_serial(lines, serial_num)
    backups = {}
    write_lines(ROBOT_PROFILE_PATH, lines, backups)
    result = read_all()
    result.update({"message": "相机 SN 配置已更新", "backup_paths": list(backups.values())})
    return result


def update_coffee_drinks(payload):
    raw_drinks = payload.get("drink_ids")
    if not isinstance(raw_drinks, dict):
        fail("invalid_request", "drink_ids 必须是对象")
    text = read_text(HTTP_BRIDGE_PATH)
    changed = False
    for key in DRINK_KEYS:
        if key not in raw_drinks:
            continue
        try:
            drink_id = int(raw_drinks[key])
        except (TypeError, ValueError):
            fail("invalid_request", f"{key} 的饮品 ID 必须是整数")
        if drink_id < 0:
            fail("invalid_request", f"{key} 的饮品 ID 不能小于 0")
        pattern = re.compile(rf"([\"']{re.escape(key)}[\"']\s*:\s*)(\d+)")
        text, count = pattern.subn(rf"\g<1>{drink_id}", text, count=1)
        if count == 0:
            fail("invalid_config", f"未找到饮品映射：{key}")
        changed = True
    if not changed:
        fail("invalid_request", "没有可写入的饮品 ID")
    backups = {}
    backup_file(HTTP_BRIDGE_PATH, backups)
    HTTP_BRIDGE_PATH.write_text(text, encoding="utf-8")
    result = read_all()
    result.update({"message": "咖啡机饮品 ID 已更新", "backup_paths": list(backups.values())})
    return result


def update_coffee_machine(payload):
    sn = validate_sn(payload.get("sn"), "咖啡机 SN")
    base_url = str(payload.get("base_url") or "").strip()
    if not base_url:
        fail("invalid_request", "咖啡机地址不能为空")
    if not re.match(r"^https?://", base_url):
        fail("invalid_request", "咖啡机地址必须以 http:// 或 https:// 开头")
    backups = {}
    pipeline_lines = read_lines(PIPELINE_PATH)
    replace_scalar_in_block(pipeline_lines, "coffee_machine_api", "sn", sn)
    write_lines(PIPELINE_PATH, pipeline_lines, backups)
    interfaces_lines = read_lines(INTERFACES_PATH)
    count = replace_all_scalar_keys(interfaces_lines, {"sn": sn, "base_url": base_url})
    if count == 0:
        fail("invalid_config", "INTERFACES.yaml 中未找到 sn/base_url 配置")
    write_lines(INTERFACES_PATH, interfaces_lines, backups)
    result = read_all()
    result.update({"message": "咖啡机 SN / 地址已更新", "backup_paths": list(backups.values())})
    return result


def main():
    if len(sys.argv) < 2:
        fail("invalid_request", "缺少操作模式")
    mode = sys.argv[1]
    payload = load_payload()
    if mode == "read":
        emit(read_all())
    elif mode == "robot":
        emit(update_robot(payload))
    elif mode == "camera":
        emit(update_camera(payload))
    elif mode == "ros-domain":
        emit(update_ros_domain(payload))
    elif mode == "behavior-tree":
        emit(update_behavior_tree(payload))
    elif mode == "coffee-drinks":
        emit(update_coffee_drinks(payload))
    elif mode == "coffee-machine":
        emit(update_coffee_machine(payload))
    else:
        fail("invalid_request", f"未知配置操作：{mode}")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:
        fail("config_info_failed", str(exc))
'''

    def run_config_info_script(self, mode: str, payload: dict[str, Any] | None = None, *, timeout: float = 15) -> dict[str, Any]:
        probe = self.probe_container_runtime()
        if not probe.get("ok") or not probe.get("running"):
            return {
                "ok": False,
                "reason": probe.get("reason") or "container_not_running",
                "message": probe.get("message") or f"容器 {self.container_name} 未运行",
            }
        payload_text = json.dumps(payload or {}, ensure_ascii=False)
        command = (
            f"set -e; cd {shlex.quote(self.container_repo_root)}; "
            "if [ -f /opt/ros/humble/setup.bash ]; then source /opt/ros/humble/setup.bash; fi; "
            "if [ -f install/setup.bash ]; then source install/setup.bash; fi; "
            + " ".join(
                [
                    shlex.quote(self.container_python),
                    "-c",
                    shlex.quote(self.container_config_script()),
                    shlex.quote(mode),
                    shlex.quote(payload_text),
                ]
            )
        )
        result = self.docker_exec_bash(command, timeout=timeout)
        parsed = self.parse_json_output(result)
        parsed["returncode"] = result.returncode
        if result.stderr:
            parsed["stderr"] = result.stderr.strip()
        if result.returncode != 0:
            parsed["ok"] = False
            parsed.setdefault("reason", "config_info_failed")
            parsed["message"] = parsed.get("message") or result.stderr.strip() or result.stdout.strip() or "配置信息操作失败"
        return parsed

    def config_info(self) -> dict[str, Any]:
        payload = self.run_config_info_script("read")
        self.log(
            payload.get("message") or "配置信息读取完成",
            level="info" if payload.get("ok") else "error",
            action="config.read",
        )
        return payload

    def update_config_info(self, section: str, payload: dict[str, Any]) -> dict[str, Any]:
        allowed_sections = {"robot", "camera", "coffee-drinks", "coffee-machine", "ros-domain", "behavior-tree"}
        if section not in allowed_sections:
            return {"ok": False, "reason": "invalid_request", "message": f"未知配置项：{section}"}
        if self._busy_action:
            return {"ok": False, "reason": "busy", "message": "当前正在执行流程，暂时不能修改配置信息"}
        if self.check_process_running("cerebellum") or self.check_process_running("brain"):
            return {"ok": False, "reason": "system_running", "message": "请先停止当前业务程序，再修改配置信息"}
        try:
            with self.action_context(f"config-{section}"):
                backup = self.backup_container_relative_files(CONFIG_BACKUP_RELATIVE_PATHS.get(section, ()))
                if not backup.get("ok"):
                    self._last_result = backup
                    self.log(
                        backup.get("message") or "配置信息写入前备份失败",
                        level="error",
                        action=f"config.{section}.backup",
                        details=backup,
                    )
                    return backup
                result = self.run_config_info_script(section, payload, timeout=20)
                result["backup_paths"] = backup.get("backup_paths", [])
                result["backup_steps"] = backup.get("steps", [])
                self._last_result = result
                self.log(
                    result.get("message") or "配置信息写入完成",
                    level="info" if result.get("ok") else "error",
                    action=f"config.{section}.write",
                    backup_paths=result.get("backup_paths", []),
                )
                return result
        except RuntimeError as exc:
            return {"ok": False, "reason": "busy", "message": str(exc)}

    def detect_realsense_cameras(self) -> dict[str, Any]:
        result = self.run_host_command(["rs-enumerate-devices", "-s"], timeout=10)
        if result.returncode != 0:
            payload = completed_payload(result, default_message="相机检测失败")
            payload["reason"] = "camera_detect_failed"
            return payload
        serials: list[str] = []
        for line in result.stdout.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            match = re.search(r"(?:Serial Number|Serial number|serial number|serial|SN)\s*:?\s*([A-Za-z0-9_.:-]+)", stripped)
            if match:
                candidate = match.group(1)
            else:
                parts = re.findall(r"[A-Za-z0-9_.:-]{6,}", stripped)
                candidate = parts[-1] if parts else ""
            if candidate and candidate not in serials:
                serials.append(candidate)
        payload = {
            "ok": True,
            "message": f"检测到 {len(serials)} 个相机",
            "serials": serials,
            "stdout": result.stdout.strip(),
        }
        self.log(payload["message"], action="config.camera.detect")
        return payload

    def module_spec(self, module: str) -> ModuleSpec:
        if module not in MODULES:
            raise ValueError(f"未知模块：{module}")
        return MODULES[module]

    def process_pattern(self, module_or_pattern: str) -> str:
        return MODULES[module_or_pattern].process_pattern if module_or_pattern in MODULES else module_or_pattern

    def module_stop_patterns(self, spec: ModuleSpec) -> tuple[str, ...]:
        patterns = []
        for pattern in (spec.process_pattern, *spec.stop_patterns):
            if pattern and pattern not in patterns:
                patterns.append(pattern)
        return tuple(patterns)

    def process_matches_pattern(self, command: str, pattern: str) -> bool:
        if pattern not in command:
            return False
        probe_fragments = (
            "pgrep",
            "pkill",
            "grep ",
            "ps -eo",
            "process_matches_pattern",
        )
        return not any(fragment in command for fragment in probe_fragments)

    def container_process_snapshot(
        self,
        *,
        timeout: float | None = None,
        probe: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        probe = probe or self.probe_container_runtime()
        if not probe.get("ok") or not probe.get("running"):
            return {
                "ok": bool(probe.get("ok")),
                "reason": probe.get("reason") or "container_not_running",
                "message": probe.get("message") or f"容器 {self.container_name} 未运行",
                "container_runtime": probe,
                "processes": [],
            }

        result = self.docker_exec_bash(
            "ps -eo pid=,ppid=,stat=,args=",
            timeout=timeout or self.PROCESS_PROBE_TIMEOUT_SECONDS,
        )
        processes: list[dict[str, str]] = []
        if result.returncode == 0:
            for raw_line in (result.stdout or "").splitlines():
                parts = raw_line.strip().split(None, 3)
                if len(parts) < 4:
                    continue
                pid, ppid, stat, command = parts
                if "Z" in stat:
                    continue
                processes.append({"pid": pid, "ppid": ppid, "stat": stat, "command": command})

        if result.returncode != 0:
            reason = "process_probe_timeout" if result.returncode == 124 else "process_probe_failed"
            return {
                "ok": False,
                "reason": reason,
                "message": output_text(result.stderr).strip()
                or output_text(result.stdout).strip()
                or "容器进程状态探测失败",
                "returncode": result.returncode,
                "container_runtime": probe,
                "processes": processes,
            }

        return {
            "ok": True,
            "reason": "",
            "message": "容器进程状态探测完成",
            "returncode": result.returncode,
            "container_runtime": probe,
            "processes": processes,
        }

    def process_probe_summary(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        return {
            "ok": bool(snapshot.get("ok")),
            "reason": snapshot.get("reason", ""),
            "message": snapshot.get("message", ""),
            "returncode": snapshot.get("returncode"),
            "process_count": len(snapshot.get("processes") or []),
        }

    def matching_processes(
        self,
        module_or_pattern: str,
        *,
        process_snapshot: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> list[dict[str, str]]:
        pattern = self.process_pattern(module_or_pattern)
        snapshot = process_snapshot or self.container_process_snapshot(timeout=timeout)
        if not snapshot.get("ok"):
            return []

        matches: list[dict[str, str]] = []
        for process in snapshot.get("processes") or []:
            command = process.get("command", "")
            if not self.process_matches_pattern(command, pattern):
                continue
            matches.append(process)
        return matches

    def matching_processes_for_patterns(
        self,
        patterns: tuple[str, ...] | list[str],
        *,
        process_snapshot: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> list[dict[str, Any]]:
        snapshot = process_snapshot or self.container_process_snapshot(timeout=timeout)
        if not snapshot.get("ok"):
            return []

        matches: list[dict[str, Any]] = []
        for process in snapshot.get("processes") or []:
            command = process.get("command", "")
            matched_patterns = [
                pattern
                for pattern in patterns
                if self.process_matches_pattern(command, pattern)
            ]
            if not matched_patterns:
                continue
            matches.append(
                {
                    **process,
                    "matched_pattern": matched_patterns[0],
                    "matched_patterns": matched_patterns,
                }
            )
        return matches

    def check_process_running(self, module_or_pattern: str) -> bool:
        return bool(self.matching_processes(module_or_pattern))

    def any_process_running(self, patterns: tuple[str, ...] | list[str]) -> bool:
        return bool(self.matching_processes_for_patterns(patterns))

    def handeye_target_patterns(self, target: str) -> tuple[str, ...]:
        if target == "cerebellum":
            return (HANDEYE_CEREBELLUM_PATTERN, HANDEYE_CEREBELLUM_LAUNCH_PATTERN)
        if target == "brain":
            return (HANDEYE_BRAIN_PATTERN,)
        raise ValueError(f"未知手眼标定目标：{target}")

    def handeye_process_patterns(self) -> tuple[str, ...]:
        patterns: list[str] = []
        for pattern in (
            *self.handeye_target_patterns("brain"),
            *self.handeye_target_patterns("cerebellum"),
        ):
            if pattern and pattern not in patterns:
                patterns.append(pattern)
        return tuple(patterns)

    def is_handeye_process_command(self, command: str) -> bool:
        return any(marker in command for marker in HANDEYE_PROCESS_MARKERS)

    def business_module_processes(self, process_snapshot: dict[str, Any]) -> dict[str, list[dict[str, str]]]:
        business_processes: dict[str, list[dict[str, str]]] = {}
        for module in MODULES:
            matches = [
                process
                for process in self.matching_processes(module, process_snapshot=process_snapshot)
                if not self.is_handeye_process_command(process.get("command", ""))
            ]
            business_processes[module] = matches
        return business_processes

    def handeye_runtime_snapshot(self, process_snapshot: dict[str, Any] | None = None) -> dict[str, Any]:
        snapshot = process_snapshot or self.container_process_snapshot()
        return {
            "process_probe": self.process_probe_summary(snapshot),
            "cerebellum": {
                "running": bool(self.matching_processes_for_patterns(
                    self.handeye_target_patterns("cerebellum"),
                    process_snapshot=snapshot,
                )),
                "processes": self.matching_processes_for_patterns(
                    self.handeye_target_patterns("cerebellum"),
                    process_snapshot=snapshot,
                ),
            },
            "brain": {
                "running": bool(self.matching_processes_for_patterns(
                    self.handeye_target_patterns("brain"),
                    process_snapshot=snapshot,
                )),
                "processes": self.matching_processes_for_patterns(
                    self.handeye_target_patterns("brain"),
                    process_snapshot=snapshot,
                ),
            },
        }

    def ensure_handeye_can_start(self, target_patterns: tuple[str, ...], label: str) -> dict[str, Any]:
        probe = self.probe_container_runtime()
        if not probe.get("ok") or not probe.get("running"):
            return {
                "ok": False,
                "reason": "container_not_running",
                "message": probe.get("message") or f"容器 {self.container_name} 未运行",
            }

        process_snapshot = self.container_process_snapshot()
        if not process_snapshot.get("ok"):
            return {
                "ok": False,
                "reason": process_snapshot.get("reason") or "process_probe_failed",
                "message": process_snapshot.get("message") or "无法确认容器内进程状态",
                "process_probe": self.process_probe_summary(process_snapshot),
            }

        business_processes = self.business_module_processes(process_snapshot)
        if any(business_processes.values()):
            return {
                "ok": False,
                "reason": "system_running",
                "message": "请先一键停止当前业务程序，再启动手眼标定",
                "business_processes": business_processes,
            }

        running_processes = self.matching_processes_for_patterns(
            target_patterns,
            process_snapshot=process_snapshot,
        )
        if running_processes:
            return {
                "ok": True,
                "skipped": True,
                "message": f"{label}已在运行，跳过重复启动",
                "processes": running_processes,
                "process_snapshot": self.process_probe_summary(process_snapshot),
            }

        return {"ok": True, "process_snapshot": self.process_probe_summary(process_snapshot)}

    def finish_handeye_payload(self, payload: dict[str, Any], *, action: str) -> dict[str, Any]:
        payload["action"] = action
        self._last_result = payload
        self.log(
            payload.get("message") or "手眼标定操作完成",
            level="info" if payload.get("ok") else "error",
            action=action,
            details=payload,
        )
        return payload

    def _start_handeye_process(
        self,
        *,
        label: str,
        target: str,
        target_patterns: tuple[str, ...],
        log_path: str,
        inner_command: str,
        action: str,
    ) -> dict[str, Any]:
        guard = self.ensure_handeye_can_start(target_patterns, label)
        if not guard.get("ok") or guard.get("skipped"):
            return self.finish_handeye_payload(guard, action=action)

        result = self.docker_exec_bash(self.container_bootstrap(inner_command), timeout=8)
        if result.returncode != 0:
            payload = completed_payload(result, default_message=f"{label}启动失败")
            payload["reason"] = "handeye_start_failed"
            payload["log_path"] = log_path
            return self.finish_handeye_payload(payload, action=action)

        if not self.wait_for_any_process_state(target_patterns, should_run=True, timeout=5.0):
            log_tail = self.read_handeye_logs(target=target, line_count=120)
            payload = {
                "ok": False,
                "reason": "startup_timeout",
                "message": f"等待{label}进程启动超时",
                "pid": (result.stdout or "").strip(),
                "log_path": log_path,
                "log_tail": log_tail.get("content") if log_tail.get("ok") else log_tail.get("message"),
            }
            return self.finish_handeye_payload(payload, action=action)

        processes = self.matching_processes_for_patterns(target_patterns)
        payload = {
            "ok": True,
            "message": f"{label}已启动",
            "pid": (result.stdout or "").strip(),
            "log_path": log_path,
            "processes": processes,
        }
        return self.finish_handeye_payload(payload, action=action)

    def start_handeye_cerebellum(self) -> dict[str, Any]:
        try:
            with self.action_context("handeye-cerebellum-start"):
                inner = (
                    f"nohup ./{shlex.quote(HANDEYE_CEREBELLUM_PATTERN)} "
                    f"> {shlex.quote(HANDEYE_CEREBELLUM_LOG)} 2>&1 < /dev/null & echo $!"
                )
                return self._start_handeye_process(
                    label="手眼标定-小脑",
                    target="cerebellum",
                    target_patterns=self.handeye_target_patterns("cerebellum"),
                    log_path=HANDEYE_CEREBELLUM_LOG,
                    inner_command=inner,
                    action="handeye.cerebellum.start",
                )
        except RuntimeError as exc:
            return {"ok": False, "reason": "busy", "message": str(exc)}

    def start_handeye_brain(self) -> dict[str, Any]:
        try:
            with self.action_context("handeye-brain-start"):
                inner = (
                    f"nohup python3 {shlex.quote(HANDEYE_BRAIN_PATTERN)} "
                    "--config-yaml tools/tf_infos/handeye_config.yaml "
                    "--debug-print-samples "
                    f"--report-json {shlex.quote(HANDEYE_REPORT_JSON)} "
                    f"> {shlex.quote(HANDEYE_BRAIN_LOG)} 2>&1 < /dev/null & echo $!"
                )
                return self._start_handeye_process(
                    label="手眼标定-大脑流程",
                    target="brain",
                    target_patterns=self.handeye_target_patterns("brain"),
                    log_path=HANDEYE_BRAIN_LOG,
                    inner_command=inner,
                    action="handeye.brain.start",
                )
        except RuntimeError as exc:
            return {"ok": False, "reason": "busy", "message": str(exc)}

    def _stop_handeye_locked(self, *, action: str = "handeye.stop") -> dict[str, Any]:
        probe = self.probe_container_runtime()
        if not probe.get("ok") or not probe.get("running"):
            payload = {
                "ok": True,
                "message": f"容器 {self.container_name} 未运行，手眼标定视为已停止",
                "skipped": True,
            }
            return self.finish_handeye_payload(payload, action=action)

        patterns = self.handeye_process_patterns()
        if not self.any_process_running(patterns):
            payload = {"ok": True, "message": "未检测到手眼标定进程", "skipped": True}
            return self.finish_handeye_payload(payload, action=action)

        steps = []
        for pattern in patterns:
            result = self.docker_exec_bash(
                f"pkill -TERM -f {shlex.quote(pattern)}",
                timeout=self.FAST_TIMEOUT_SECONDS,
            )
            steps.append({
                "pattern": pattern,
                "signal": "TERM",
                "ok": result.returncode in (0, 1),
                "returncode": result.returncode,
                "message": result.stderr.strip() or result.stdout.strip(),
            })

        stopped = self.wait_for_any_process_state(patterns, should_run=False, timeout=self.SHUTDOWN_TIMEOUT_SECONDS)
        if not stopped:
            for pattern in patterns:
                result = self.docker_exec_bash(
                    f"pkill -KILL -f {shlex.quote(pattern)}",
                    timeout=self.FAST_TIMEOUT_SECONDS,
                )
                steps.append({
                    "pattern": pattern,
                    "signal": "KILL",
                    "ok": result.returncode in (0, 1),
                    "returncode": result.returncode,
                    "message": result.stderr.strip() or result.stdout.strip(),
                })
            stopped = self.wait_for_any_process_state(patterns, should_run=False, timeout=3.0)

        payload = {
            "ok": stopped and all(step["ok"] for step in steps),
            "reason": "" if stopped else "shutdown_timeout",
            "message": "手眼标定已停止" if stopped else "手眼标定进程未能退出",
            "steps": steps,
        }
        return self.finish_handeye_payload(payload, action=action)

    def stop_handeye(self) -> dict[str, Any]:
        try:
            with self.action_context("handeye-stop"):
                return self._stop_handeye_locked()
        except RuntimeError as exc:
            return {"ok": False, "reason": "busy", "message": str(exc)}

    def read_handeye_logs(self, *, target: str = "brain", line_count: int = 500) -> dict[str, Any]:
        target = str(target or "brain").strip()
        if target not in HANDEYE_LOG_TARGETS:
            return {"ok": False, "reason": "invalid_request", "message": "未知手眼标定日志类型"}

        probe = self.probe_container_runtime()
        if not probe.get("ok") or not probe.get("running"):
            return {
                "ok": False,
                "reason": "container_not_running",
                "message": probe.get("message") or f"容器 {self.container_name} 未运行",
            }

        line_count = max(1, min(int(line_count), 2000))
        path = HANDEYE_LOG_TARGETS[target]
        command = (
            f"if [ ! -f {shlex.quote(path)} ]; then "
            f"echo '文件不存在：{path}'; exit 2; "
            f"fi; tail -n {line_count} {shlex.quote(path)}"
        )
        result = self.docker_exec_bash(command, timeout=self.COMMAND_TIMEOUT_SECONDS)
        if result.returncode == 2:
            return {
                "ok": False,
                "reason": "file_not_found",
                "message": f"文件不存在：{path}",
                "target": target,
                "path": path,
            }
        if result.returncode != 0:
            payload = completed_payload(result, default_message="读取手眼标定日志失败")
            payload["reason"] = "handeye_log_read_failed"
            payload["target"] = target
            payload["path"] = path
            return payload
        return {
            "ok": True,
            "message": "手眼标定日志读取完成",
            "target": target,
            "path": path,
            "content": result.stdout or "",
        }

    def module_residual_processes(self) -> dict[str, Any]:
        snapshot = self.container_process_snapshot()
        return {
            "process_probe": self.process_probe_summary(snapshot),
            "brain": {
                "patterns": list(self.module_stop_patterns(MODULES["brain"])),
                "processes": self.matching_processes_for_patterns(
                    self.module_stop_patterns(MODULES["brain"]),
                    process_snapshot=snapshot,
                ),
            },
            "cerebellum": {
                "patterns": list(self.module_stop_patterns(MODULES["cerebellum"])),
                "processes": self.matching_processes_for_patterns(
                    self.module_stop_patterns(MODULES["cerebellum"]),
                    process_snapshot=snapshot,
                ),
            },
        }

    def module_residual_counts(self, residuals: dict[str, Any]) -> dict[str, int]:
        return {
            "brain": len(residuals.get("brain", {}).get("processes") or []),
            "cerebellum": len(residuals.get("cerebellum", {}).get("processes") or []),
        }

    def module_runtime_snapshot(self, process_snapshot: dict[str, Any] | None = None) -> dict[str, Any]:
        process_snapshot = process_snapshot or self.container_process_snapshot()
        cerebellum_processes = self.matching_processes("cerebellum", process_snapshot=process_snapshot)
        brain_processes = self.matching_processes("brain", process_snapshot=process_snapshot)
        probe_summary = self.process_probe_summary(process_snapshot)
        process_probe_ok = bool(process_snapshot.get("ok"))
        return {
            "process_probe": probe_summary,
            "cerebellum": {
                "running": bool(cerebellum_processes) if process_probe_ok else False,
                "unknown": not process_probe_ok,
                "processes": cerebellum_processes,
            },
            "brain": {
                "running": bool(brain_processes) if process_probe_ok else False,
                "unknown": not process_probe_ok,
                "processes": brain_processes,
            },
        }

    def verify_startup_stable(self) -> dict[str, Any]:
        samples = []
        consecutive_ok = 0
        attempt = 0
        deadline = time.monotonic() + self.FINAL_STARTUP_VERIFY_TIMEOUT_SECONDS
        required_successes = self.FINAL_STARTUP_VERIFY_REQUIRED_CONSECUTIVE_SUCCESSES

        while True:
            attempt += 1
            snapshot = self.module_runtime_snapshot()
            sample_ok = snapshot["cerebellum"]["running"] and snapshot["brain"]["running"]
            consecutive_ok = consecutive_ok + 1 if sample_ok else 0
            samples.append(
                {
                    "attempt": attempt,
                    "ok": sample_ok,
                    "consecutive_ok": consecutive_ok,
                    **snapshot,
                }
            )

            if consecutive_ok >= required_successes:
                return {
                    "ok": True,
                    "message": "大小脑稳定性确认通过",
                    "required_consecutive_successes": required_successes,
                    "samples": samples,
                }

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(self.FINAL_STARTUP_VERIFY_INTERVAL_SECONDS, remaining))

        missing = []
        last_sample = samples[-1] if samples else {}
        if not last_sample.get("cerebellum", {}).get("running"):
            missing.append("小脑")
        if not last_sample.get("brain", {}).get("running"):
            missing.append("大脑")
        message = f"{'、'.join(missing) or '业务进程'}未稳定运行"
        return {
            "ok": False,
            "message": message,
            "required_consecutive_successes": required_successes,
            "samples": samples,
        }

    def wait_for_process_state(self, pattern: str, *, should_run: bool, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            process_snapshot = self.container_process_snapshot()
            if process_snapshot.get("ok") and bool(self.matching_processes(pattern, process_snapshot=process_snapshot)) == should_run:
                return True
            time.sleep(self.POLL_INTERVAL_SECONDS)
        return False

    def wait_for_any_process_state(self, patterns: tuple[str, ...], *, should_run: bool, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            process_snapshot = self.container_process_snapshot()
            if not process_snapshot.get("ok"):
                time.sleep(self.POLL_INTERVAL_SECONDS)
                continue
            running = any(
                self.process_matches_pattern(process.get("command", ""), pattern)
                for process in process_snapshot.get("processes") or []
                for pattern in patterns
            )
            if running == should_run:
                return True
            time.sleep(self.POLL_INTERVAL_SECONDS)
        return False

    def ensure_xhost_access(self) -> dict[str, Any]:
        if self.resolve_host_command("xhost") is None:
            message = (
                "宿主机未找到 xhost 命令，已跳过图形化授权；"
                "请确认控制服务运行在真实宿主机上，且 PATH 包含常见系统目录"
            )
            self.log(message, level="warning", action="xhost")
            return {"ok": False, "reason": "xhost_unavailable", "message": message}

        display = os.environ.get("DISPLAY")
        candidates = []
        for candidate in (display, ":0", ":1", ":10", ":100"):
            if candidate and candidate not in candidates:
                candidates.append(candidate)

        steps = []
        for candidate in candidates:
            env = os.environ.copy()
            env["DISPLAY"] = candidate
            result = self.run_host_command(["xhost", "+"], timeout=self.FAST_TIMEOUT_SECONDS, env=env)
            message = result.stderr.strip() or result.stdout.strip()
            step = {"display": candidate, "ok": result.returncode == 0, "message": message}
            steps.append(step)
            if result.returncode == 0:
                os.environ["DISPLAY"] = candidate
                self.log(f"xhost 检查通过，DISPLAY={candidate}", action="xhost")
                return {"ok": True, "message": f"xhost 已授权：{candidate}", "display": candidate, "steps": steps}

        message = "DISPLAY 或 xhost 检查失败"
        self.log(message, level="error", action="xhost", steps=steps)
        return {"ok": False, "reason": "xhost_failed", "message": message, "steps": steps}

    def mark_host_audio_restore_needed(self, context: str):
        self._host_audio_restore_needed = True
        self._host_audio_restore_context = context

    def clear_host_audio_restore_needed(self):
        self._host_audio_restore_needed = False
        self._host_audio_restore_context = ""

    def release_host_audio(self) -> dict[str, Any]:
        steps = []
        for command in (
            ["pactl", "exit"],
            ["systemctl", "--user", "stop", "pulseaudio.service", "pulseaudio.socket"],
            ["pulseaudio", "--kill"],
        ):
            result = self.run_host_command(command, timeout=self.FAST_TIMEOUT_SECONDS)
            steps.append(
                {
                    "command": " ".join(command),
                    "ok": result.returncode == 0,
                    "message": result.stderr.strip() or result.stdout.strip(),
                }
            )
        ok = any(step["ok"] for step in steps)
        self.mark_host_audio_restore_needed("启动前音频释放")
        message = "宿主机音频释放命令已执行" if ok else "宿主机音频释放存在告警"
        self.log(message, level="info" if ok else "warning", action="audio.release", steps=steps)
        return {"ok": ok, "message": message, "steps": steps}

    def restore_host_audio_if_needed(self) -> dict[str, Any]:
        if not self._host_audio_restore_needed:
            return {"ok": True, "skipped": True, "message": "宿主机音频无需恢复"}

        steps = []
        for command in (
            ["systemctl", "--user", "start", "pulseaudio.socket", "pulseaudio.service"],
            ["pulseaudio", "--start"],
        ):
            result = self.run_host_command(command, timeout=self.FAST_TIMEOUT_SECONDS)
            steps.append(
                {
                    "command": " ".join(command),
                    "ok": result.returncode == 0,
                    "message": result.stderr.strip() or result.stdout.strip(),
                }
            )

        verify = self.run_host_command(["pactl", "info"], timeout=self.FAST_TIMEOUT_SECONDS)
        ok = verify.returncode == 0 or any(step["ok"] for step in steps)
        if ok:
            self.clear_host_audio_restore_needed()
        message = "宿主机音频恢复完成" if ok else "宿主机音频恢复存在告警"
        self.log(message, level="info" if ok else "error", action="audio.restore", steps=steps)
        return {"ok": ok, "message": message, "steps": steps, "verify": completed_payload(verify)}

    def sync_container_alsa_devices(self) -> dict[str, Any]:
        command = r"""
python3 - <<'PY'
import grp
import os
import re
import stat
from pathlib import Path

snd_dir = Path("/dev/snd")
snd_dir.mkdir(parents=True, exist_ok=True)
audio_gid = None
try:
    audio_gid = grp.getgrnam("audio").gr_gid
except KeyError:
    pass

created = 0
updated = 0
with open("/proc/asound/devices", encoding="utf-8", errors="replace") as stream:
    for raw_line in stream:
        line = raw_line.rstrip()
        minor_match = re.match(r"\s*(\d+):", line)
        if not minor_match:
            continue
        minor = int(minor_match.group(1))
        name = ""
        if "timer" in line:
            name = "timer"
        elif "control" in line:
            card = re.search(r"\[\s*(\d+)\]", line)
            if card:
                name = f"controlC{card.group(1)}"
        elif "digital audio playback" in line:
            pcm = re.search(r"\[\s*(\d+)-\s*(\d+)\]", line)
            if pcm:
                name = f"pcmC{pcm.group(1)}D{pcm.group(2)}p"
        elif "digital audio capture" in line:
            pcm = re.search(r"\[\s*(\d+)-\s*(\d+)\]", line)
            if pcm:
                name = f"pcmC{pcm.group(1)}D{pcm.group(2)}c"
        if not name:
            continue
        path = snd_dir / name
        if not path.exists():
            os.mknod(path, stat.S_IFCHR | 0o660, os.makedev(116, minor))
            created += 1
        if audio_gid is not None:
            os.chown(path, 0, audio_gid)
        os.chmod(path, 0o660)
        updated += 1

print(f"alsa_device_nodes_created={created} updated={updated}")
PY
"""
        result = self.docker_exec_bash(command, timeout=10)
        payload = completed_payload(result, default_message="容器 ALSA 设备节点同步完成")
        payload["reason"] = "" if payload["ok"] else "alsa_device_sync_failed"
        self.log(
            payload.get("message") or "容器 ALSA 设备节点同步结束",
            level="info" if payload.get("ok") else "warning",
            action="audio.sync-container-devices",
            details=payload,
        )
        return payload

    def prepare_container_audio(self) -> dict[str, Any]:
        if os.environ.get("ALPHABRAIN_SKIP_CONTAINER_AUDIO", "").strip().lower() in {"1", "true", "yes", "on"}:
            payload = {
                "ok": True,
                "skipped": True,
                "reason": "container_audio_skipped",
                "message": "已跳过容器音频初始化",
            }
            self.log(payload["message"], action="audio.prepare-container", details=payload)
            return payload

        device_sync = self.sync_container_alsa_devices()
        audio_script = os.environ.get("ALPHABRAIN_CONTAINER_AUDIO_SCRIPT", "/root/sdk_3328/aiui_node/audio.sh")
        command = (
            f"if [ ! -f {shlex.quote(audio_script)} ]; then "
            f"echo '音频初始化脚本不存在：{shlex.quote(audio_script)}'; exit 1; "
            "fi; "
            f"chmod +x {shlex.quote(audio_script)}; "
            f"cd {shlex.quote(str(Path(audio_script).parent))}; "
            f"bash {shlex.quote(audio_script)}"
        )
        result = self.docker_exec_bash(command, timeout=40)
        payload = completed_payload(result, default_message="容器音频初始化完成")
        payload["reason"] = "" if payload["ok"] else "audio_bootstrap_failed"
        payload["device_sync"] = device_sync
        self.log(
            payload.get("message") or "容器音频初始化结束",
            level="info" if payload.get("ok") else "error",
            action="audio.prepare-container",
            details=payload,
        )
        return payload

    def audio_hardware_confirmation_required(self, payload: dict[str, Any]) -> bool:
        if payload.get("ok") or payload.get("reason") != "audio_bootstrap_failed":
            return False
        text = "\n".join(
            output_text(payload.get(key))
            for key in ("message", "stdout", "stderr")
        )
        return "未识别到" in text and any(
            marker in text
            for marker in ("音频设备", "播放设备", "录音设备")
        )

    def start_module(self, module: str, *, internal: bool = False) -> dict[str, Any]:
        spec = self.module_spec(module)
        if not internal:
            with self.action_context(f"start-{module}"):
                return self._start_module(spec)
        return self._start_module(spec)

    def _start_module(self, spec: ModuleSpec) -> dict[str, Any]:
        probe = self.probe_container_runtime()
        if not probe.get("ok") or not probe.get("running"):
            return {
                "ok": False,
                "reason": "container_not_running",
                "message": f"容器 {self.container_name} 未运行",
            }

        process_snapshot = self.container_process_snapshot()
        if not process_snapshot.get("ok"):
            payload = {
                "ok": False,
                "reason": process_snapshot.get("reason") or "process_probe_failed",
                "message": process_snapshot.get("message") or f"无法确认{spec.label}是否已在运行",
                "process_probe": self.process_probe_summary(process_snapshot),
            }
            self.log(payload["message"], level="error", action=f"module.{spec.key}.start", details=payload)
            return payload

        handeye_processes = self.matching_processes_for_patterns(
            self.handeye_process_patterns(),
            process_snapshot=process_snapshot,
        )
        if handeye_processes:
            message = "手眼标定正在运行，请先停止手眼标定，再启动业务程序"
            payload = {
                "ok": False,
                "reason": "handeye_running",
                "message": message,
                "processes": handeye_processes,
            }
            self.log(message, level="warning", action=f"module.{spec.key}.start", details=payload)
            return payload

        running_processes = self.matching_processes(spec.key, process_snapshot=process_snapshot)
        if running_processes:
            message = f"{spec.label}已在运行，跳过启动"
            payload = {"ok": True, "message": message, "skipped": True, "processes": running_processes}
            self.log(message, action=f"module.{spec.key}.start", details=payload)
            return payload

        inner = (
            f"nohup bash {shlex.quote(spec.script_path)} "
            "> /dev/null 2>&1 < /dev/null & echo $!"
        )
        result = self.docker_exec_bash(self.container_bootstrap(inner), timeout=8)
        launch_timed_out = result.returncode == 124
        if result.returncode != 0 and not launch_timed_out:
            payload = completed_payload(result, default_message=f"{spec.label} 启动失败")
            payload["reason"] = "start_command_failed"
            self.log(payload["message"], level="error", action=f"module.{spec.key}.start")
            return payload

        if not self.wait_for_process_state(spec.process_pattern, should_run=True, timeout=self.STARTUP_TIMEOUT_SECONDS):
            if launch_timed_out:
                payload = completed_payload(result, default_message=f"{spec.label} 启动命令超时")
                payload["reason"] = "start_command_timeout"
                self.log(payload["message"], level="error", action=f"module.{spec.key}.start")
                return payload
            message = f"等待{spec.label}启动超时：{spec.process_pattern}"
            self.log(message, level="error", action=f"module.{spec.key}.start")
            return {"ok": False, "reason": "startup_timeout", "message": message}

        running_processes = self.matching_processes(spec.key)
        message = f"{spec.label}已启动：{spec.script_path}"
        payload = {
            "ok": True,
            "message": message,
            "pid": result.stdout.strip(),
            "log_path": self.module_log_hint(spec.key),
            "processes": running_processes,
        }
        if launch_timed_out:
            payload["launch_warning"] = "启动命令返回超时，但目标进程已运行"
            payload["launch_returncode"] = result.returncode
            payload["launch_message"] = (result.stderr or "").strip() or (result.stdout or "").strip()
        self.log(message, action=f"module.{spec.key}.start", details=payload)
        return payload

    def stop_module(self, module: str, *, force: bool = False, internal: bool = False) -> dict[str, Any]:
        spec = self.module_spec(module)
        if not internal:
            with self.action_context(f"stop-{module}"):
                return self._stop_module(spec, force=force)
        return self._stop_module(spec, force=force)

    def _stop_module(self, spec: ModuleSpec, *, force: bool = False) -> dict[str, Any]:
        probe = self.probe_container_runtime()
        if not probe.get("ok") or not probe.get("running"):
            return {"ok": True, "message": f"容器 {self.container_name} 未运行，{spec.label}视为已停止", "skipped": True}

        stop_patterns = self.module_stop_patterns(spec)
        if not self.any_process_running(stop_patterns):
            return {"ok": True, "message": f"{spec.label} 未运行", "skipped": True}

        signal_name = "-KILL" if force else "-TERM"
        steps = []
        for pattern in stop_patterns:
            result = self.docker_exec_bash(
                f"pkill {signal_name} -f {shlex.quote(pattern)}",
                timeout=self.FAST_TIMEOUT_SECONDS,
            )
            step = {
                "pattern": pattern,
                "ok": result.returncode in (0, 1),
                "returncode": result.returncode,
                "message": result.stderr.strip() or result.stdout.strip(),
            }
            steps.append(step)
            if result.returncode not in (0, 1):
                payload = completed_payload(result, ok_codes=(0, 1), default_message=f"{spec.label} 停止命令失败")
                payload["reason"] = "stop_command_failed"
                payload["steps"] = steps
                self.log(payload["message"], level="error", action=f"module.{spec.key}.stop", steps=steps)
                return payload

        timeout = 5.0 if force else self.SHUTDOWN_TIMEOUT_SECONDS
        if not self.wait_for_any_process_state(stop_patterns, should_run=False, timeout=timeout):
            if not force:
                return self._stop_module(spec, force=True)
            message = f"{spec.label}进程未能退出"
            self.log(message, level="error", action=f"module.{spec.key}.stop", steps=steps)
            return {"ok": False, "reason": "shutdown_timeout", "message": message, "steps": steps}

        message = f"{spec.label}已{'强制' if force else ''}停止"
        self.log(message, action=f"module.{spec.key}.stop", steps=steps)
        return {"ok": True, "message": message, "steps": steps}

    def interrupt_brain_process(self) -> dict[str, Any]:
        spec = MODULES["brain"]
        result = self.docker_exec_bash(
            f"pkill -INT -f {shlex.quote(spec.process_pattern)}",
            timeout=self.FAST_TIMEOUT_SECONDS,
        )
        ok = result.returncode in (0, 1)
        return {
            "ok": ok,
            "message": "已发送 Ctrl+C 到大脑进程" if result.returncode == 0 else "未检测到可中断的大脑进程",
            "returncode": result.returncode,
            "stdout": (result.stdout or "").strip(),
            "stderr": (result.stderr or "").strip(),
        }

    def cleanup_container_processes(self, module: str | None = None, *, force: bool = False) -> dict[str, Any]:
        if not self.probe_container_runtime().get("running"):
            return {"ok": True, "message": "容器未运行，跳过残留进程清理", "skipped": True}

        if module in MODULES:
            patterns = list(self.module_stop_patterns(MODULES[module]))
        else:
            patterns = [RESIDUAL_PROCESS_PATTERN]
        steps = []
        for pattern in patterns:
            signal_name = "-KILL" if force else "-TERM"
            result = self.docker_exec_bash(f"pkill {signal_name} -f {shlex.quote(pattern)}", timeout=5)
            steps.append(
                {
                    "pattern": pattern,
                    "ok": result.returncode in (0, 1),
                    "returncode": result.returncode,
                    "message": result.stderr.strip() or result.stdout.strip(),
                }
            )
        ok = all(step["ok"] for step in steps)
        message = "残留进程清理命令已执行" if ok else "残留进程清理存在失败"
        self.log(
            message,
            level="info" if ok else "error",
            action="cleanup.processes",
            module=module,
            force=force,
            steps=steps,
        )
        return {"ok": ok, "message": message, "module": module, "force": force, "steps": steps}

    def stop_competing_plan_nodes_before_release(self) -> dict[str, Any]:
        steps = []
        if not self.probe_container_runtime().get("running"):
            return {"ok": True, "message": "容器未运行，跳过当前动作节点清理", "steps": steps}
        for pattern in PRE_SHUTDOWN_COMPETING_PLAN_PATTERNS:
            result = self.docker_exec_bash(f"pkill -TERM -f {shlex.quote(pattern)}", timeout=self.FAST_TIMEOUT_SECONDS)
            steps.append(
                {
                    "pattern": pattern,
                    "ok": result.returncode in (0, 1),
                    "returncode": result.returncode,
                    "message": result.stderr.strip() or result.stdout.strip(),
                }
            )
        ok = all(step["ok"] for step in steps)
        return {"ok": ok, "message": "当前动作节点清理完成" if ok else "当前动作节点清理存在失败", "steps": steps}

    def run_pre_shutdown_release_task(self) -> dict[str, Any]:
        if not self.probe_container_runtime().get("running"):
            return {
                "ok": False,
                "message": f"容器 {self.container_name} 未运行，无法执行左臂收尾动作",
                "reason": "container_not_running",
            }

        command = (
            "set -e; "
            f"cd {shlex.quote(self.container_repo_root)}; "
            "if [ -f /opt/ros/humble/setup.bash ]; then source /opt/ros/humble/setup.bash; fi; "
            "if [ -f install/setup.bash ]; then source install/setup.bash; fi; "
            f"{shlex.quote(self.container_python)} {shlex.quote(PRE_SHUTDOWN_RELEASE_SCRIPT)} "
            f"--action-name {shlex.quote(PRE_SHUTDOWN_RELEASE_ACTION)} "
            f"--timeout {PRE_SHUTDOWN_RELEASE_WAIT_SECONDS} --json"
        )
        result = self.docker_exec_bash(command, timeout=PRE_SHUTDOWN_RELEASE_COMMAND_TIMEOUT_SECONDS)
        payload = self.parse_json_output(result)
        payload["returncode"] = result.returncode
        if result.returncode != 0:
            payload["ok"] = False
            payload.setdefault("reason", "pre_shutdown_release_failed")
            payload["message"] = payload.get("message") or result.stderr.strip() or result.stdout.strip() or "左臂收尾动作失败"
        self.log(
            payload.get("message") or ("左臂收尾动作完成" if payload.get("ok") else "左臂收尾动作失败"),
            level="info" if payload.get("ok") else "error",
            action="safety.pre-shutdown-release",
            details=payload,
        )
        return payload

    def arm_task_status_snapshot(self) -> dict[str, Any]:
        if not self.probe_container_runtime().get("running"):
            return {
                "ok": True,
                "active": False,
                "message": f"容器 {self.container_name} 未运行，视为没有机械臂动作",
                "tasks": [],
                "active_tasks": [],
            }
        script = r'''
import json
import sys
from pathlib import Path

repo_root = Path.cwd()
sys.path.insert(0, str(repo_root))
sys.path.insert(0, str(repo_root / "src" / "utils"))

from utils.task_shm_manager import TaskShmManager

status_names = __STATUS_NAMES__
active_statuses = set(__ACTIVE_STATUSES__)
tasks = []
active_tasks = []

for name in status_names:
    reader = TaskShmManager.get_reader(name)
    data = reader.get(force_update=True)
    if not isinstance(data, dict):
        continue
    for task_id, task_info in data.items():
        if not isinstance(task_info, dict):
            continue
        status = str(task_info.get("status") or "")
        item = {
            "shm": name,
            "task_id": str(task_id),
            "status": status,
            "message": str(task_info.get("message") or task_info.get("reason") or ""),
        }
        tasks.append(item)
        if status in active_statuses:
            active_tasks.append(item)

print(json.dumps({
    "ok": True,
    "active": bool(active_tasks),
    "message": "检测到机械臂动作运行中" if active_tasks else "机械臂动作空闲",
    "tasks": tasks,
    "active_tasks": active_tasks,
}, ensure_ascii=False))
'''
        script = script.replace("__STATUS_NAMES__", repr(list(PRE_SHUTDOWN_ARM_STATUS_NAMES)))
        script = script.replace("__ACTIVE_STATUSES__", repr(list(PRE_SHUTDOWN_ACTIVE_TASK_STATUSES)))
        inner = " ".join([shlex.quote(self.container_python), "-c", shlex.quote(script)])
        result = self.docker_exec_bash(self.container_bootstrap(inner), timeout=self.FAST_TIMEOUT_SECONDS)
        payload = self.parse_json_output(result)
        payload["returncode"] = result.returncode
        if result.stderr:
            payload["stderr"] = result.stderr.strip()
        if result.returncode != 0:
            payload["ok"] = False
            payload.setdefault("reason", "arm_status_probe_failed")
            payload["message"] = payload.get("message") or result.stderr.strip() or result.stdout.strip() or "机械臂动作状态读取失败"
        return payload

    def wait_for_arm_tasks_idle_before_release(self) -> dict[str, Any]:
        deadline = time.monotonic() + PRE_SHUTDOWN_IDLE_WAIT_SECONDS
        last_snapshot: dict[str, Any] | None = None
        while True:
            snapshot = self.arm_task_status_snapshot()
            last_snapshot = snapshot
            if not snapshot.get("ok"):
                return {
                    "ok": False,
                    "reason": snapshot.get("reason") or "arm_status_probe_failed",
                    "message": "无法确认机械臂动作状态，跳过关机前收尾动作",
                    "snapshot": snapshot,
                }
            if not snapshot.get("active"):
                return {
                    "ok": True,
                    "message": "机械臂动作空闲，可以执行关机前收尾动作",
                    "snapshot": snapshot,
                }
            if time.monotonic() >= deadline:
                return {
                    "ok": False,
                    "reason": "arm_action_running",
                    "message": "机械臂动作仍在运行，已跳过关机前收尾动作以避免动作叠加",
                    "active_tasks": snapshot.get("active_tasks", []),
                    "snapshot": snapshot,
                }
            time.sleep(PRE_SHUTDOWN_IDLE_POLL_INTERVAL_SECONDS)

    def snapshot_fully_running(self, snapshot: dict[str, Any]) -> bool:
        return bool(
            snapshot.get("cerebellum", {}).get("running")
            and snapshot.get("brain", {}).get("running")
        )

    def rollback_startup_failure(self) -> list[dict[str, Any]]:
        steps = []
        initial_snapshot = self.module_runtime_snapshot()
        steps.append({"step": "rollback_initial_snapshot", "ok": True, **initial_snapshot})

        brain = self.stop_module("brain", internal=True)
        steps.append({"step": "rollback_stop_brain", **brain})
        cerebellum = self.stop_module("cerebellum", internal=True)
        steps.append({"step": "rollback_stop_cerebellum", **cerebellum})

        brain_cleanup = self.cleanup_container_processes("brain", force=True)
        steps.append({"step": "rollback_force_cleanup_brain", **brain_cleanup})
        cerebellum_cleanup = self.cleanup_container_processes("cerebellum", force=True)
        steps.append({"step": "rollback_force_cleanup_cerebellum", **cerebellum_cleanup})
        cleanup = self.cleanup_container_processes(force=True)
        steps.append({"step": "rollback_cleanup_residual_processes", **cleanup})

        brain_left = self.any_process_running(self.module_stop_patterns(MODULES["brain"]))
        cerebellum_left = self.any_process_running(self.module_stop_patterns(MODULES["cerebellum"]))
        final_snapshot = self.module_runtime_snapshot()
        final_ok = not brain_left and not cerebellum_left
        final_step = {
            "step": "rollback_final_snapshot",
            "ok": final_ok,
            "message": "启动失败回滚完成" if final_ok else "启动失败回滚后仍检测到业务进程残留",
            "brain_stop_patterns_running": brain_left,
            "cerebellum_stop_patterns_running": cerebellum_left,
            **final_snapshot,
        }
        steps.append(final_step)
        if not final_ok:
            self.log(final_step["message"], level="error", action="start.rollback", details=final_step)
        return steps

    def start_all(self, *, ignore_audio_error: bool = False) -> dict[str, Any]:
        with self.action_context("start"):
            steps = []
            try:
                self.set_state(SystemState.CHECKING)
                self.log("=== 启动流程开始 ===", action="start")

                handeye_processes = self.matching_processes_for_patterns(self.handeye_process_patterns())
                if handeye_processes:
                    self.set_state(SystemState.STANDBY)
                    result = {
                        "ok": False,
                        "action": "start",
                        "state": SystemState.STANDBY,
                        "reason": "handeye_running",
                        "message": "手眼标定正在运行，请先停止手眼标定，再启动业务程序",
                        "processes": handeye_processes,
                        "status": self.status(),
                    }
                    self._last_result = result
                    self.log(result["message"], level="warning", action="start", details=result)
                    return result

                for step_name, callback, required in (
                    ("ensure_xhost_access", self.ensure_xhost_access, False),
                    ("release_host_audio", self.release_host_audio, False),
                    ("ensure_container_running", self.ensure_container_running, True),
                    ("prepare_container_audio", self.prepare_container_audio, False),
                ):
                    payload = callback()
                    steps.append({"step": step_name, **payload})
                    if (
                        step_name == "prepare_container_audio"
                        and self.audio_hardware_confirmation_required(payload)
                    ):
                        if not ignore_audio_error:
                            restore = self.restore_host_audio_if_needed()
                            steps.append({"step": "restore_host_audio", **restore})
                            self.set_state(SystemState.STANDBY)
                            result = {
                                "ok": False,
                                "action": "start",
                                "state": SystemState.STANDBY,
                                "message": "音响/麦克风启动异常，请排查硬件连接。是否仍然继续启动？",
                                "reason": "audio_bootstrap_confirmation_required",
                                "steps": steps,
                                "status": self.status(),
                            }
                            self._last_result = result
                            self.log(
                                "音响/麦克风启动异常，等待用户确认是否继续启动",
                                level="warning",
                                action="start",
                                details=payload,
                            )
                            return result
                        steps.append(
                            {
                                "step": "audio_bootstrap_confirmed",
                                "ok": True,
                                "message": "已确认忽略音响/麦克风异常，继续启动大小脑",
                            }
                        )
                        self.log(
                            "音响/麦克风启动异常，用户确认后继续启动大小脑",
                            level="warning",
                            action="start",
                            details=payload,
                        )
                    if required and not payload.get("ok"):
                        raise RuntimeError(payload.get("message") or f"{step_name} 失败")

                self.set_state(SystemState.STARTING)
                cerebellum = self.start_module("cerebellum", internal=True)
                steps.append({"step": "start_cerebellum", **cerebellum})
                if not cerebellum.get("ok"):
                    raise RuntimeError(cerebellum.get("message") or "小脑启动失败")

                brain = self.start_module("brain", internal=True)
                steps.append({"step": "start_brain", **brain})
                if not brain.get("ok"):
                    self.stop_module("cerebellum", internal=True)
                    raise RuntimeError(brain.get("message") or "大脑启动失败")

                verify = self.verify_startup_stable()
                steps.append({"step": "verify_startup_stable", **verify})
                if not verify.get("ok"):
                    final_snapshot = self.module_runtime_snapshot()
                    final_ok = self.snapshot_fully_running(final_snapshot)
                    final_recheck = {
                        "step": "startup_final_recheck",
                        "ok": final_ok,
                        "message": "最终复查通过，启动继续" if final_ok else verify.get("message") or "系统启动确认失败",
                        **final_snapshot,
                    }
                    steps.append(final_recheck)
                    if final_ok:
                        self.log(
                            "稳定性确认早期采样失败，但最终状态健康，启动继续",
                            level="warning",
                            action="start",
                            details=final_recheck,
                        )
                    else:
                        raise RuntimeError(verify.get("message") or "系统启动确认失败")

                self.set_state(SystemState.RUNNING)
                result = {
                    "ok": True,
                    "action": "start",
                    "state": SystemState.RUNNING,
                    "message": "系统启动完成",
                    "steps": steps,
                    "status": self.status(),
                }
                self._last_result = result
                self.log("=== 系统启动完成 ===", action="start")
                return result
            except Exception as exc:
                steps.extend(self.rollback_startup_failure())
                restore = self.restore_host_audio_if_needed()
                steps.append({"step": "restore_host_audio", **restore})
                self.set_state(SystemState.ERROR)
                result = {
                    "ok": False,
                    "action": "start",
                    "state": SystemState.ERROR,
                    "message": str(exc),
                    "reason": "startup_failed",
                    "steps": steps,
                    "status": self.status(),
                }
                self._last_result = result
                self.log(f"启动失败：{exc}", level="error", action="start")
                return result

    def stop_all(self, *, safety_context: str = "shutdown", restore_audio: bool = True, action: str = "stop") -> dict[str, Any]:
        with self.action_context(action):
            return self._stop_all_locked(safety_context=safety_context, restore_audio=restore_audio, action=action)

    def _stop_all_locked(self, *, safety_context: str, restore_audio: bool, action: str) -> dict[str, Any]:
        steps = []
        failure_details: dict[str, Any] | None = None
        try:
            self.set_state(SystemState.STOPPING)
            self.log("=== 停止流程开始 ===", action=action)

            handeye_processes = self.matching_processes_for_patterns(self.handeye_process_patterns())
            if handeye_processes:
                handeye = self._stop_handeye_locked(action=f"{action}.handeye-stop")
                steps.append({"step": "stop_handeye", "initial_processes": handeye_processes, **handeye})
                if not handeye.get("ok"):
                    raise RuntimeError(handeye.get("message") or "手眼标定进程未能退出")

            brain_stop_patterns = self.module_stop_patterns(MODULES["brain"])
            cerebellum_stop_patterns = self.module_stop_patterns(MODULES["cerebellum"])

            brain_main_running = self.check_process_running("brain")
            brain_stop_running = self.any_process_running(brain_stop_patterns)
            if brain_main_running:
                interrupt = self.interrupt_brain_process()
                steps.append({"step": "interrupt_brain", **interrupt})
                if not self.wait_for_any_process_state(
                    brain_stop_patterns,
                    should_run=False,
                    timeout=self.SHUTDOWN_TIMEOUT_SECONDS,
                ):
                    forced = self.stop_module("brain", force=True, internal=True)
                    steps.append({"step": "force_stop_brain", **forced})
                    if not forced.get("ok"):
                        raise RuntimeError(forced.get("message") or "大脑进程未能退出")
            elif brain_stop_running:
                steps.append({"step": "interrupt_brain", "ok": True, "message": "大脑主进程未运行，跳过 Ctrl+C", "skipped": True})
                brain = self.stop_module("brain", internal=True)
                steps.append({"step": "stop_brain_residuals", **brain})
                if not brain.get("ok"):
                    raise RuntimeError(brain.get("message") or "大脑残留进程未能退出")
            else:
                steps.append({"step": "interrupt_brain", "ok": True, "message": "大脑未运行，跳过"})

            cerebellum_main_running = self.check_process_running("cerebellum")
            cerebellum_stop_running = self.any_process_running(cerebellum_stop_patterns)
            if cerebellum_main_running:
                idle = self.wait_for_arm_tasks_idle_before_release()
                steps.append({"step": "wait_arm_tasks_idle_before_release", **idle})
                if idle.get("ok"):
                    competing = self.stop_competing_plan_nodes_before_release()
                    steps.append({"step": "stop_competing_plan_nodes", **competing})
                    release = self.run_pre_shutdown_release_task()
                    steps.append({"step": "pre_shutdown_release", **release})
                    if not release.get("ok"):
                        self.log("左臂收尾失败，继续停止小脑", level="error", action=action)
                else:
                    steps.append({
                        "step": "pre_shutdown_release",
                        "ok": True,
                        "skipped": True,
                        "reason": idle.get("reason") or "arm_not_idle",
                        "message": idle.get("message") or "机械臂未空闲，跳过关机前收尾动作",
                    })
                    self.log(
                        idle.get("message") or "机械臂未空闲，跳过关机前收尾动作",
                        level="warning",
                        action=action,
                        details=idle,
                    )
            else:
                steps.append({"step": "pre_shutdown_release", "ok": True, "message": "小脑主进程未运行，跳过左臂收尾动作", "skipped": True})

            if cerebellum_stop_running:
                cerebellum = self.stop_module("cerebellum", internal=True)
                steps.append({"step": "stop_cerebellum", **cerebellum})
                if not cerebellum.get("ok"):
                    raise RuntimeError(cerebellum.get("message") or "小脑进程未能退出")
            else:
                steps.append({"step": "stop_cerebellum", "ok": True, "message": "未检测到小脑停止模式进程，跳过停止", "skipped": True})

            cleanup = self.cleanup_container_processes()
            steps.append({"step": "cleanup_residual_processes", **cleanup})

            residuals_before_force = self.module_residual_processes()
            residual_counts = self.module_residual_counts(residuals_before_force)
            if residual_counts["brain"] or residual_counts["cerebellum"]:
                self.log(
                    "检测到停止后模块残留，执行模块级强制清理",
                    level="warning",
                    action=action,
                    details={"residuals": residuals_before_force, "counts": residual_counts},
                )
                forced_brain = self.cleanup_container_processes("brain", force=True)
                steps.append({"step": "final_force_cleanup_brain", **forced_brain})
                forced_cerebellum = self.cleanup_container_processes("cerebellum", force=True)
                steps.append({"step": "final_force_cleanup_cerebellum", **forced_cerebellum})

                brain_cleared = self.wait_for_any_process_state(
                    brain_stop_patterns,
                    should_run=False,
                    timeout=self.FINAL_FORCE_CLEANUP_WAIT_SECONDS,
                )
                steps.append({"step": "final_wait_brain_residuals_exit", "ok": brain_cleared})
                cerebellum_cleared = self.wait_for_any_process_state(
                    cerebellum_stop_patterns,
                    should_run=False,
                    timeout=self.FINAL_FORCE_CLEANUP_WAIT_SECONDS,
                )
                steps.append({"step": "final_wait_cerebellum_residuals_exit", "ok": cerebellum_cleared})

                residuals_after_force = self.module_residual_processes()
                residual_counts = self.module_residual_counts(residuals_after_force)
                if residual_counts["brain"] or residual_counts["cerebellum"]:
                    message = (
                        "仍检测到残留的大脑或小脑进程："
                        f"brain={residual_counts['brain']}, cerebellum={residual_counts['cerebellum']}"
                    )
                    failure_details = {
                        "before_force_cleanup": residuals_before_force,
                        "after_force_cleanup": residuals_after_force,
                        "counts": residual_counts,
                        "force_cleanup": {
                            "brain": forced_brain,
                            "cerebellum": forced_cerebellum,
                            "brain_cleared": brain_cleared,
                            "cerebellum_cleared": cerebellum_cleared,
                        },
                    }
                    self.log(message, level="error", action=action, details=failure_details)
                    raise RuntimeError(message)

            if restore_audio:
                restore = self.restore_host_audio_if_needed()
                steps.append({"step": "restore_host_audio", **restore})
                if not restore.get("ok"):
                    self.set_state(SystemState.ERROR)
                    raise RuntimeError(restore.get("message") or "宿主机音频恢复失败")

            self.set_state(SystemState.STANDBY)
            result = {
                "ok": True,
                "action": action,
                "state": SystemState.STANDBY,
                "message": "业务系统已完全停止",
                "steps": steps,
                "status": self.status(),
            }
            self._last_result = result
            self.log("=== 业务系统已完全停止 ===", action=action)
            return result
        except Exception as exc:
            self.set_state(SystemState.ERROR)
            result = {
                "ok": False,
                "action": action,
                "state": SystemState.ERROR,
                "message": str(exc),
                "reason": "stop_failed",
                "steps": steps,
                "status": self.status(),
            }
            self._last_result = result
            if failure_details is not None:
                result["details"] = failure_details
            self.log(f"停止失败：{exc}", level="error", action=action, details=failure_details)
            return result

    def close_window(self) -> dict[str, Any]:
        return self.stop_all(safety_context="close", restore_audio=True, action="close-window")

    def host_power_action(self, action: str) -> dict[str, Any]:
        result = self.run_host_command(["systemctl", action], timeout=self.FAST_TIMEOUT_SECONDS)
        ok = result.returncode == 0
        payload = {
            "ok": ok,
            "message": result.stderr.strip() or result.stdout.strip() or f"{action} 命令已下发",
            "reason": "" if ok else f"host_{action}_failed",
            "returncode": result.returncode,
        }
        self.log(payload["message"], level="info" if ok else "error", action=f"host.{action}")
        return payload

    def power_action_flow(self, action: str) -> dict[str, Any]:
        if action not in {"poweroff", "reboot"}:
            raise ValueError(f"未知电源动作：{action}")
        with self.action_context(action):
            stop_result = self._stop_all_locked(safety_context="shutdown", restore_audio=False, action=action)
            steps = list(stop_result.get("steps", []))
            if not stop_result.get("ok"):
                stop_result["action"] = action
                return stop_result
            self.set_state(SystemState.POWERING_OFF if action == "poweroff" else SystemState.RESTARTING)
            power = self.host_power_action(action)
            steps.append({"step": f"host_{action}", **power})
            result = {
                "ok": bool(power.get("ok")),
                "action": action,
                "state": SystemState.POWERING_OFF if action == "poweroff" else SystemState.RESTARTING,
                "message": power.get("message") or f"{action} 命令已下发",
                "reason": "" if power.get("ok") else power.get("reason", ""),
                "steps": steps,
            }
            self._last_result = result
            return result

    def cleanup_shared_memory(self) -> dict[str, Any]:
        with self.action_context("cleanup-shm"):
            probe = self.probe_container_runtime()
            if not probe.get("ok") or not probe.get("running"):
                return {"ok": False, "reason": "container_not_running", "message": f"容器 {self.container_name} 未运行"}
            result = self.docker_exec_bash("rm -rf /dev/shm/*", timeout=10)
            payload = completed_payload(result, default_message="共享内存清理完成")
            payload["reason"] = "" if payload["ok"] else "cleanup_failed"
            payload["action"] = "cleanup-shm"
            self.log(payload["message"], level="info" if payload["ok"] else "error", action="cleanup-shm")
            self._last_result = payload
            return payload

    def settings_payload(self) -> dict[str, Any]:
        return {
            "container_name": self.container_name,
            "container_repo_root": self.container_repo_root,
            "container_python": self.container_python,
            "host": "0.0.0.0",
            "log_dir": str(WEB_LOG_DIR),
            "settings_path": str(SETTINGS_PATH),
            "host_repo_root": self.tuning_host_repo_root(),
            "recent_container_names": normalize_recent_container_names(
                self.settings.recent_container_names,
                self.container_name,
            ),
            "host_commands": {
                command: self.resolve_host_command(command) or ""
                for command in ("docker", "xhost", "systemctl", "pactl", "pulseaudio")
            },
        }

    def update_settings(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self._busy_action:
            return {"ok": False, "reason": "busy", "message": "当前正在执行流程，暂时不能切换容器"}

        old_name = self.container_name
        new_name = validate_container_name(payload.get("container_name", self.container_name))
        target_probe = self.inspect_container_runtime(new_name)
        if not target_probe.get("ok"):
            payload = {
                **target_probe,
                "ok": False,
                "old_container_name": old_name,
                "new_container_name": new_name,
                "target_container_runtime": target_probe,
            }
            self.log(payload.get("message") or "容器切换失败", level="error", action="settings.update", details=payload)
            return payload
        if not target_probe.get("exists", True):
            payload = {
                "ok": False,
                "reason": "container_not_found",
                "message": f"容器 {new_name} 不存在，请先确认容器名称",
                "old_container_name": old_name,
                "new_container_name": new_name,
                "target_container_runtime": target_probe,
            }
            self.log(payload["message"], level="error", action="settings.update", details=payload)
            return payload

        process_snapshot = self.container_process_snapshot()
        if not process_snapshot.get("ok"):
            payload = {
                "ok": False,
                "reason": process_snapshot.get("reason") or "process_probe_failed",
                "message": process_snapshot.get("message") or "无法确认当前容器进程状态",
                "old_container_name": old_name,
                "new_container_name": new_name,
                "current_container_runtime": process_snapshot.get("container_runtime"),
                "target_container_runtime": target_probe,
                "process_probe": self.process_probe_summary(process_snapshot),
            }
            self.log(payload["message"], level="error", action="settings.update", details=payload)
            return payload
        business_processes = self.business_module_processes(process_snapshot)
        handeye_processes = self.matching_processes_for_patterns(
            self.handeye_process_patterns(),
            process_snapshot=process_snapshot,
        )
        if any(business_processes.values()) or handeye_processes:
            payload = {
                "ok": False,
                "reason": "system_running",
                "message": "请先停止当前业务程序或手眼标定，再切换容器名称",
                "old_container_name": old_name,
                "new_container_name": new_name,
                "current_container_runtime": process_snapshot.get("container_runtime"),
                "target_container_runtime": target_probe,
                "business_processes": business_processes,
                "handeye_processes": handeye_processes,
            }
            self.log(payload["message"], level="warning", action="settings.update", details=payload)
            return payload

        backup = self.backup_current_settings_file()
        if not backup.get("ok"):
            self.log(
                backup.get("message") or "容器设置写入前备份失败",
                level="error",
                action="settings.backup",
                details=backup,
            )
            return backup

        self.container_name = new_name
        if payload.get("container_repo_root"):
            self.container_repo_root = str(payload["container_repo_root"]).strip()
        if payload.get("container_python"):
            self.container_python = str(payload["container_python"]).strip()
        self.settings = PowerWebSettings(
            container_name=self.container_name,
            container_repo_root=self.container_repo_root,
            container_python=self.container_python,
            log_dir=str(WEB_LOG_DIR),
            recent_container_names=normalize_recent_container_names(
                self.settings.recent_container_names if self.settings else [],
                self.container_name,
            ),
        )
        save_settings(self.settings)
        if old_name != new_name:
            self.log(f"容器名称已更新：{old_name} -> {new_name}", action="settings.update")
        containers = self.list_host_containers()
        return {
            "ok": True,
            "message": "配置已保存并立即生效",
            "old_container_name": old_name,
            "new_container_name": new_name,
            "target_container_runtime": target_probe,
            "settings": self.settings_payload(),
            "status": self.status(),
            "containers": containers.get("containers", []),
            "containers_result": containers,
            "backup_paths": backup.get("backup_paths", []),
            "backup_steps": backup.get("steps", []),
        }

    def reset_settings(self) -> dict[str, Any]:
        return self.update_settings({"container_name": "tlibotos-test", "container_repo_root": "/root/tlibotos"})

    def read_host_logs(self, line_count: int) -> list[dict[str, Any]]:
        entries = []
        for line in tail_lines(self.event_log_path, line_count):
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                entries.append({"timestamp": "", "level": "info", "source": "host", "message": line})
        return entries

    def module_log_hint(self, module: str) -> str:
        if module == "brain":
            return f"{self.container_repo_root}/logger/ABS_cerebrum_*.log"
        if module == "cerebellum":
            # return f"{self.container_repo_root}/logger/cerebellum/"
            return f"{self.container_repo_root}/logger/brain/"
        return self.container_repo_root

    def read_module_logs(self, module: str, line_count: int) -> list[str]:
        self.module_spec(module)
        if not self.probe_container_runtime().get("running"):
            return []

        script = r'''
import os
from collections import deque
from pathlib import Path

module = os.environ.get("MODULE_KEY", "")
line_count = max(1, min(int(os.environ.get("LINE_COUNT", "300")), 1000))
root = Path(".")

def safe_mtime(path):
    try:
        return path.stat().st_mtime
    except OSError:
        return 0

def tail_file(path, count):
    lines = deque(maxlen=count)
    try:
        with path.open("r", encoding="utf-8", errors="replace") as file_obj:
            for raw_line in file_obj:
                lines.append(raw_line.rstrip("\n"))
    except OSError:
        return []
    return list(lines)

if module == "brain":
    paths = sorted(root.glob("logger/ABS_cerebrum_*.log"), key=safe_mtime)[-3:]
elif module == "cerebellum":
    paths = []
    # paths.extend(root.glob("logger/cerebellum/*/launch.log"))
    # paths.extend(root.glob("logger/cerebellum/python3_*.log"))
    paths.extend(root.glob("logger/brain/*/launch.log"))
    paths.extend(root.glob("logger/brain/python3_*.log"))
    paths = sorted(paths, key=safe_mtime)[-16:]
else:
    paths = []

output = deque(maxlen=line_count)
for path in paths:
    rel = path.as_posix()
    output.append(f"===== {rel} =====")
    for line in tail_file(path, line_count):
        output.append(line)

print("\n".join(output))
'''
        command = (
            f"set -e; cd {shlex.quote(self.container_repo_root)}; "
            f"MODULE_KEY={shlex.quote(module)} LINE_COUNT={int(line_count)} "
            f"{shlex.quote(self.container_python)} - <<'PY'\n{script}\nPY"
        )
        result = self.docker_exec_bash(command, timeout=self.COMMAND_TIMEOUT_SECONDS)
        if result.returncode != 0:
            return [result.stderr.strip() or result.stdout.strip() or "读取容器日志失败"]
        return [line for line in result.stdout.splitlines() if line][-line_count:]

    def logs(self, *, target: str = "all", line_count: int = 300) -> dict[str, Any]:
        line_count = max(1, min(int(line_count), 1000))
        host_logs = self.read_host_logs(line_count)
        if target == "host":
            payload: Any = host_logs
        elif target in MODULES:
            payload = {target: self.read_module_logs(target, line_count)}
        else:
            payload = {"host": host_logs, **{key: self.read_module_logs(key, line_count) for key in MODULES}}
        return {"ok": True, "target": target, "logs": payload}

    def clear_logs(self, *, target: str = "all") -> dict[str, Any]:
        if target in {"all", "host"}:
            try:
                self.event_log_path.write_text("", encoding="utf-8")
            except Exception:
                pass
        message = "宿主机日志已清空；容器原生日志保留"
        if target in MODULES:
            message = "容器原生日志保留，不在 H5 中清空"
        self.log(f"日志视图已清空：{target}", action="logs.clear")
        return {"ok": True, "message": message, "target": target}

    def export_logs(self, *, target: str = "all") -> dict[str, Any]:
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        safe_target = re.sub(r"[^A-Za-z0-9_-]", "_", target or "all")
        export_path = WEB_EXPORT_DIR / f"{safe_target}_log_{timestamp}.txt"
        payload = self.logs(target=target, line_count=1000).get("logs")

        lines = []
        if isinstance(payload, list):
            for entry in payload:
                lines.append(json.dumps(entry, ensure_ascii=False) if isinstance(entry, dict) else str(entry))
        elif isinstance(payload, dict):
            for key, value in payload.items():
                lines.append(f"===== {key} =====")
                if isinstance(value, list):
                    for item in value:
                        lines.append(json.dumps(item, ensure_ascii=False) if isinstance(item, dict) else str(item))
                else:
                    lines.append(str(value))
        else:
            lines.append(str(payload or ""))

        try:
            export_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        except Exception as exc:
            return {"ok": False, "reason": "export_logs_failed", "message": f"导出日志失败：{exc}"}
        self.log(f"日志导出完成：{export_path}", action="logs.export")
        return {
            "ok": True,
            "message": f"日志导出完成：{export_path}",
            "archive_name": export_path.name,
            "archive_path": str(export_path),
            "target": target,
        }

    def export_full_archive(self) -> dict[str, Any]:
        payload = self.log_exporter.export()
        self.log(payload.get("message", "日志包导出完成"), level="info" if payload.get("ok") else "error", action="logs.export-full")
        return payload

    def export_container_logs(self, *, log_date: str | None = None) -> dict[str, Any]:
        probe = self.probe_container_runtime()
        if not probe.get("ok") or not probe.get("running"):
            return {
                "ok": False,
                "reason": "container_not_running",
                "message": probe.get("message") or f"容器 {self.container_name} 未运行",
            }

        if log_date:
            log_date = str(log_date).strip()
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", log_date):
                return {"ok": False, "reason": "invalid_date", "message": "日志日期格式必须是 YYYY-MM-DD"}
        else:
            date_result = self.docker_exec_bash("date +%F", timeout=self.FAST_TIMEOUT_SECONDS)
            if date_result.returncode != 0:
                return completed_payload(date_result, default_message="读取容器日期失败")
            date_lines = [line.strip() for line in date_result.stdout.splitlines() if line.strip()]
            if not date_lines:
                return {"ok": False, "reason": "container_date_empty", "message": "读取容器日期失败：输出为空"}
            log_date = date_lines[-1]

        timestamp = time.strftime("%Y%m%d_%H%M%S")
        safe_container = re.sub(r"[^A-Za-z0-9_.-]", "_", self.container_name)
        date_compact = log_date.replace("-", "")
        archive_name = f"container_logs_{safe_container}_{date_compact}_{timestamp}.zip"
        export_path = WEB_EXPORT_DIR / archive_name
        remote_archive = f"/tmp/{archive_name}"

        script = r'''
import json
import os
import sys
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

target_date = os.environ["TARGET_DATE"]
archive_path = Path(os.environ["ARCHIVE_PATH"])
root = Path.cwd()

try:
    start_dt = datetime.strptime(target_date, "%Y-%m-%d")
except ValueError:
    print(json.dumps({"ok": False, "reason": "invalid_date", "message": "日志日期格式必须是 YYYY-MM-DD"}, ensure_ascii=False))
    sys.exit(0)

end_dt = start_dt + timedelta(days=1)
start_ts = start_dt.timestamp()
end_ts = end_dt.timestamp()

def safe_stat(path):
    try:
        return path.stat()
    except OSError:
        return None

def safe_mtime(path):
    stat_result = safe_stat(path)
    return stat_result.st_mtime if stat_result else 0

entries = []

for path in sorted(root.glob(f"logger/ABS_cerebrum_{target_date}*.log"), key=safe_mtime):
    entries.append(("brain", path))

# for path in sorted(root.glob(f"logger/cerebellum/{target_date}-*/launch.log"), key=safe_mtime):
for path in sorted(root.glob(f"logger/brain/{target_date}-*/launch.log"), key=safe_mtime):
    entries.append(("cerebellum", path))

# for path in sorted(root.glob("logger/cerebellum/python3_*.log"), key=safe_mtime):
for path in sorted(root.glob("logger/brain/python3_*.log"), key=safe_mtime):
    stat_result = safe_stat(path)
    if stat_result and start_ts <= stat_result.st_mtime < end_ts:
        entries.append(("cerebellum", path))

seen = set()
unique_entries = []
for category, path in entries:
    try:
        rel = path.relative_to(root).as_posix()
    except ValueError:
        continue
    if rel in seen or not path.is_file():
        continue
    seen.add(rel)
    unique_entries.append((category, path, rel))

if not unique_entries:
    print(json.dumps({
        "ok": False,
        "reason": "container_logs_not_found",
        "message": f"当前容器 {target_date} 未找到大小脑日志",
        "date": target_date,
    }, ensure_ascii=False))
    sys.exit(0)

archive_path.parent.mkdir(parents=True, exist_ok=True)
manifest = {
    "date": target_date,
    "repo_root": str(root),
    "file_count": 0,
    "files": [],
}

with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
    for category, path, rel in unique_entries:
        stat_result = safe_stat(path)
        if not stat_result:
            continue
        archive.write(path, rel)
        manifest["files"].append({
            "category": category,
            "path": rel,
            "size": stat_result.st_size,
            "mtime": datetime.fromtimestamp(stat_result.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
        })
    manifest["file_count"] = len(manifest["files"])
    archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))

print(json.dumps({
    "ok": True,
    "message": f"容器日志已打包：{archive_path}",
    "archive_path": str(archive_path),
    "date": target_date,
    "file_count": manifest["file_count"],
}, ensure_ascii=False))
'''
        command = (
            f"set -e; cd {shlex.quote(self.container_repo_root)}; "
            f"TARGET_DATE={shlex.quote(log_date)} ARCHIVE_PATH={shlex.quote(remote_archive)} "
            f"{shlex.quote(self.container_python)} - <<'PY'\n{script}\nPY"
        )
        result = self.docker_exec_bash(command, timeout=60)
        payload = self.parse_json_output(result)
        if result.returncode != 0:
            payload["ok"] = False
            payload.setdefault("reason", "container_log_export_failed")
            payload["message"] = payload.get("message") or result.stderr.strip() or result.stdout.strip() or "容器日志打包失败"
        if not payload.get("ok"):
            self.log(payload.get("message", "容器日志导出失败"), level="error", action="logs.export-container", details=payload)
            return payload

        copy_result = self.run_host_command(
            ["docker", "cp", f"{self.container_name}:{remote_archive}", str(export_path)],
            timeout=30,
        )
        self.docker_exec_bash(f"rm -f {shlex.quote(remote_archive)}", timeout=self.FAST_TIMEOUT_SECONDS)
        if copy_result.returncode != 0:
            payload = completed_payload(copy_result, default_message="复制容器日志包到宿主机失败")
            payload["reason"] = "docker_cp_failed"
            self.log(payload["message"], level="error", action="logs.export-container", details=payload)
            return payload

        payload.update(
            {
                "archive_name": archive_name,
                "archive_path": str(export_path),
                "container_name": self.container_name,
            }
        )
        payload["message"] = f"容器日志导出完成：{export_path}"
        self.log(payload["message"], action="logs.export-container", details=payload)
        return payload

    def download_path(self, archive_name: str) -> Path | None:
        for root in (WEB_EXPORT_DIR.resolve(),):
            candidate = (root / archive_name).resolve()
            if root in candidate.parents and candidate.exists() and candidate.is_file():
                return candidate
        return None

    def status(self) -> dict[str, Any]:
        probe = self.probe_container_runtime()
        process_snapshot = self.container_process_snapshot(probe=probe)
        runtime = self.module_runtime_snapshot(process_snapshot=process_snapshot)
        cerebellum_runtime = runtime["cerebellum"]
        brain_runtime = runtime["brain"]
        cerebellum_running = cerebellum_runtime["running"]
        brain_running = brain_runtime["running"]
        process_probe = runtime.get("process_probe", {"ok": True})
        process_probe_ok = bool(process_probe.get("ok"))

        with self._lock:
            busy_action = self._busy_action
            state = self._state
            runtime_started_at = self._runtime_started_at

        if not busy_action and state not in {SystemState.POWERING_OFF, SystemState.RESTARTING}:
            if not process_probe_ok:
                state = SystemState.ERROR
            elif cerebellum_running and brain_running:
                state = SystemState.RUNNING
            elif cerebellum_running or brain_running:
                state = SystemState.PARTIAL
            else:
                state = SystemState.STANDBY

            if state in {SystemState.RUNNING, SystemState.PARTIAL} and runtime_started_at is None:
                self._runtime_started_at = time.monotonic()
                runtime_started_at = self._runtime_started_at
            if state == SystemState.STANDBY:
                self._runtime_started_at = None
                runtime_started_at = None
            with self._lock:
                self._state = state

        runtime_seconds = int(time.monotonic() - runtime_started_at) if runtime_started_at else 0
        return {
            "ok": True,
            "state": state,
            "busy": bool(busy_action),
            "busy_action": busy_action,
            "runtime_seconds": runtime_seconds,
            "container_name": self.container_name,
            "container_running": bool(probe.get("running")),
            "container_runtime": probe,
            "process_probe": process_probe,
            "modules": {
                "cerebellum": {
                    "label": MODULES["cerebellum"].label,
                    "running": cerebellum_running,
                    "unknown": bool(cerebellum_runtime.get("unknown")),
                    "script_path": MODULES["cerebellum"].script_path,
                    "process_pattern": MODULES["cerebellum"].process_pattern,
                    "processes": cerebellum_runtime["processes"],
                },
                "brain": {
                    "label": MODULES["brain"].label,
                    "running": brain_running,
                    "unknown": bool(brain_runtime.get("unknown")),
                    "script_path": MODULES["brain"].script_path,
                    "process_pattern": MODULES["brain"].process_pattern,
                    "processes": brain_runtime["processes"],
                },
            },
            "settings": self.settings_payload(),
            "last_result": self._last_result,
        }

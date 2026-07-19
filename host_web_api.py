#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""FastAPI entrypoint for the host-side LAN H5 power-control page."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles


try:
    from .controller import HostPowerWebController
except ImportError:  # Direct execution from this directory.
    from controller import HostPowerWebController


APP_ROOT = Path(__file__).resolve().parent
WEB_ROOT = APP_ROOT / "web"


def read_app_version() -> str:
    env_version = os.environ.get("ALPHABRAIN_POWER_WEB_VERSION", "").strip()
    if env_version:
        return env_version.lstrip("v")
    version_file = APP_ROOT / "VERSION"
    if version_file.exists():
        return version_file.read_text(encoding="utf-8").strip().lstrip("v") or "0.0.0"
    return "0.0.0"


APP_VERSION = read_app_version()
TOKEN = os.environ.get("ALPHABRAIN_POWER_WEB_TOKEN", "").strip()

CONTROLLER = HostPowerWebController()

APP = FastAPI(title="AlphaBrain Host LAN Power Control Web", version=APP_VERSION)
APP.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("ALPHABRAIN_POWER_WEB_CORS", "*").split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
APP.mount("/web", StaticFiles(directory=str(WEB_ROOT)), name="web")


def require_token(request: Request):
    if not TOKEN:
        return True
    auth = request.headers.get("Authorization", "")
    header_token = request.headers.get("X-AlphaBrain-Token", "")
    query_token = request.query_params.get("token", "")
    if auth == f"Bearer {TOKEN}" or header_token == TOKEN or query_token == TOKEN:
        return True
    raise HTTPException(status_code=401, detail={"ok": False, "reason": "unauthorized", "message": "未授权访问"})


def ok_or_raise(payload: dict):
    if payload.get("ok", False):
        return payload
    reason = payload.get("reason", "")
    if reason in {"invalid_request", "invalid_settings", "invalid_parameter", "invalid_config"}:
        status_code = 400
    elif reason in {"busy", "system_running", "handeye_running", "audio_bootstrap_confirmation_required", "container_not_running"}:
        status_code = 409
    elif reason == "unauthorized":
        status_code = 401
    elif reason in {"file_not_found", "node_not_found", "parameter_not_found", "container_not_found"}:
        status_code = 404
    elif reason in {"docker_unavailable", "docker_error"}:
        status_code = 503
    else:
        status_code = 500
    raise HTTPException(status_code=status_code, detail=payload)


@APP.get("/")
def root():
    return FileResponse(WEB_ROOT / "index.html")


@APP.get("/api/status")
def api_status(_: bool = Depends(require_token)):
    payload = CONTROLLER.status()
    payload["app_version"] = APP_VERSION
    return payload


@APP.get("/api/version")
def api_version(_: bool = Depends(require_token)):
    return {"ok": True, "version": APP_VERSION}


@APP.get("/api/settings")
def api_settings(_: bool = Depends(require_token)):
    return {"ok": True, "settings": CONTROLLER.settings_payload()}


@APP.get("/api/containers")
def api_containers(_: bool = Depends(require_token)):
    return CONTROLLER.list_host_containers()


@APP.post("/api/settings")
def api_update_settings(payload: dict, _: bool = Depends(require_token)):
    try:
        return ok_or_raise(CONTROLLER.update_settings(payload))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"ok": False, "reason": "invalid_settings", "message": str(exc)})


@APP.post("/api/settings/reset")
def api_reset_settings(_: bool = Depends(require_token)):
    return ok_or_raise(CONTROLLER.reset_settings())


@APP.get("/api/tuning/actions")
def api_tuning_actions(_: bool = Depends(require_token)):
    return CONTROLLER.tuning_actions()


@APP.get("/api/tuning/modules")
def api_tuning_modules(_: bool = Depends(require_token)):
    return CONTROLLER.tuning_modules()


@APP.get("/api/tuning/modules/{module_id}/groups/{group_id}/actions")
def api_tuning_group_actions(module_id: str, group_id: str, _: bool = Depends(require_token)):
    return ok_or_raise(CONTROLLER.tuning_group_actions(module_id, group_id))


@APP.get("/api/tuning/modules/{module_id}/groups/{group_id}/actions/{action_id}")
def api_read_tuning_group_action(module_id: str, group_id: str, action_id: str, _: bool = Depends(require_token)):
    return ok_or_raise(CONTROLLER.read_tuning_group_action(module_id, group_id, action_id))


@APP.post("/api/tuning/modules/{module_id}/groups/{group_id}/actions/{action_id}")
def api_update_tuning_group_action(module_id: str, group_id: str, action_id: str, payload: dict, _: bool = Depends(require_token)):
    return ok_or_raise(CONTROLLER.update_tuning_group_action(module_id, group_id, action_id, payload))


@APP.get("/api/tuning/actions/{action_id}")
def api_read_tuning_action(action_id: str, _: bool = Depends(require_token)):
    return ok_or_raise(CONTROLLER.read_tuning_action(action_id))


@APP.post("/api/tuning/actions/{action_id}")
def api_update_tuning_action(action_id: str, payload: dict, _: bool = Depends(require_token)):
    return ok_or_raise(CONTROLLER.update_tuning_action(action_id, payload))


@APP.post("/api/tuning/actions/{action_id}/current-arm-pose")
def api_read_current_arm_pose(action_id: str, _: bool = Depends(require_token)):
    return ok_or_raise(CONTROLLER.read_current_arm_pose(action_id))


@APP.get("/api/config-info")
def api_config_info(_: bool = Depends(require_token)):
    return ok_or_raise(CONTROLLER.config_info())


@APP.post("/api/config-info/detect-cameras")
def api_detect_config_cameras(_: bool = Depends(require_token)):
    return ok_or_raise(CONTROLLER.detect_realsense_cameras())


@APP.post("/api/config-info/{section}")
def api_update_config_info(section: str, payload: dict, _: bool = Depends(require_token)):
    return ok_or_raise(CONTROLLER.update_config_info(section, payload))


@APP.get("/api/logs")
def api_logs(
    target: str = Query("all"),
    line_count: int = Query(300, ge=1, le=1000),
    _: bool = Depends(require_token),
):
    return CONTROLLER.logs(target=target, line_count=line_count)


@APP.post("/api/logs/clear")
def api_clear_logs(payload: dict | None = None, _: bool = Depends(require_token)):
    target = (payload or {}).get("target", "all")
    return ok_or_raise(CONTROLLER.clear_logs(target=target))


@APP.post("/api/logs/export")
def api_export_logs(payload: dict | None = None, target: str | None = None, _: bool = Depends(require_token)):
    export_target = target or (payload or {}).get("target", "all")
    return ok_or_raise(CONTROLLER.export_logs(target=export_target))


@APP.post("/api/logs/export-full")
def api_export_full_logs(_: bool = Depends(require_token)):
    return ok_or_raise(CONTROLLER.export_full_archive())


@APP.post("/api/logs/export-container")
def api_export_container_logs(payload: dict | None = None, _: bool = Depends(require_token)):
    log_date = (payload or {}).get("date") or (payload or {}).get("log_date")
    return ok_or_raise(CONTROLLER.export_container_logs(log_date=log_date))


@APP.post("/api/handeye/cerebellum/start")
def api_start_handeye_cerebellum(_: bool = Depends(require_token)):
    return ok_or_raise(CONTROLLER.start_handeye_cerebellum())


@APP.post("/api/handeye/brain/start")
def api_start_handeye_brain(_: bool = Depends(require_token)):
    return ok_or_raise(CONTROLLER.start_handeye_brain())


@APP.post("/api/handeye/stop")
def api_stop_handeye(_: bool = Depends(require_token)):
    return ok_or_raise(CONTROLLER.stop_handeye())


@APP.get("/api/handeye/logs")
def api_handeye_logs(
    target: str = Query("brain"),
    line_count: int = Query(500, ge=1, le=2000),
    _: bool = Depends(require_token),
):
    return ok_or_raise(CONTROLLER.read_handeye_logs(target=target, line_count=line_count))


@APP.get("/api/download/{archive_name}")
def api_download(archive_name: str, _: bool = Depends(require_token)):
    path = CONTROLLER.download_path(archive_name)
    if path is None:
        raise HTTPException(status_code=404, detail={"ok": False, "message": "日志文件不存在"})
    media_type = "application/zip" if path.suffix == ".zip" else "text/plain"
    return FileResponse(path, filename=path.name, media_type=media_type)


@APP.post("/api/start")
def api_start(payload: dict | None = None, _: bool = Depends(require_token)):
    ignore_audio_error = bool((payload or {}).get("ignore_audio_error"))
    return ok_or_raise(CONTROLLER.start_all(ignore_audio_error=ignore_audio_error))


@APP.post("/api/stop")
def api_stop(_: bool = Depends(require_token)):
    return ok_or_raise(CONTROLLER.stop_all(safety_context="shutdown", restore_audio=True, action="stop"))


@APP.post("/api/close-window")
def api_close_window(_: bool = Depends(require_token)):
    return ok_or_raise(CONTROLLER.close_window())


@APP.post("/api/reboot")
def api_reboot(_: bool = Depends(require_token)):
    return ok_or_raise(CONTROLLER.power_action_flow("reboot"))


@APP.post("/api/poweroff")
def api_poweroff(_: bool = Depends(require_token)):
    return ok_or_raise(CONTROLLER.power_action_flow("poweroff"))


@APP.post("/api/cleanup-shm")
def api_cleanup_shm(_: bool = Depends(require_token)):
    return ok_or_raise(CONTROLLER.cleanup_shared_memory())


@APP.post("/api/modules/{module}/start")
def api_start_module(module: str, _: bool = Depends(require_token)):
    return ok_or_raise(CONTROLLER.start_module(module))


@APP.post("/api/modules/{module}/stop")
def api_stop_module(module: str, _: bool = Depends(require_token)):
    return ok_or_raise(CONTROLLER.stop_module(module))


@APP.post("/api/preflight/cancel")
def api_cancel_preflight(_: bool = Depends(require_token)):
    return {
        "ok": True,
        "message": "宿主机 H5 版当前以同步流程执行启动前检查；如需取消，请等待当前步骤超时或完成。",
    }


def main():
    import uvicorn

    host = os.environ.get("ALPHABRAIN_POWER_WEB_HOST", "0.0.0.0")
    port = int(os.environ.get("ALPHABRAIN_POWER_WEB_PORT", "18083"))
    uvicorn.run(APP, host=host, port=port)


if __name__ == "__main__":
    main()

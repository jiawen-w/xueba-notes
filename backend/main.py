"""
学霸笔记 · FastAPI 后端（云部署版）
支持 Railway / Render / 本地运行

环境变量（必填）：
    AI_API_KEY      豆包 / Ark API Key
    AI_BASE_URL     API 地址（默认 ark.cn-beijing.volces.com）
    AI_MODEL        主模型名（默认 doubao-seed-2.0-pro）
    AI_FAST_MODEL   快速模型名（默认 deepseek-v3.2）

启动：
    uvicorn main:app --host 0.0.0.0 --port $PORT
"""

import sys
import os
import json
import uuid
import asyncio
from pathlib import Path

# bili_to_tutorial.py 与 main.py 同目录
sys.path.insert(0, str(Path(__file__).parent))
import bili_to_tutorial as btt

from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="学霸笔记 API")

# 允许前端跨域访问（GitHub Pages → Railway）
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── 路径配置 ──────────────────────────────────────────────────────────────────

# 云上用 /tmp，本地用 ~/Downloads/bili_tutorial
OUTPUT_DIR = Path(os.environ.get("OUTPUT_DIR", "/tmp/bili_tutorial"))
import tempfile

# Keep session data outside the public frames directory.
COOKIE_PATH = Path(tempfile.mkdtemp(prefix="xueba-session-")) / "cookies.txt"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# ── 内存任务存储 ──────────────────────────────────────────────────────────────

jobs: dict[str, dict] = {}


# ── 请求模型 ──────────────────────────────────────────────────────────────────

class ProbeRequest(BaseModel):
    url: str

class ConvertRequest(BaseModel):
    urls: list[str]


# ── API 路由 ──────────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    """Railway 健康检查"""
    return {"status": "ok"}


@app.post("/api/probe")
async def api_probe(req: ProbeRequest):
    """探测 URL 类型（单视频 or 合集），返回元信息"""
    loop = asyncio.get_event_loop()
    try:
        playlist = await loop.run_in_executor(None, btt.probe_playlist, req.url.strip())
    except Exception as e:
        raise HTTPException(400, f"探测失败：{e}")

    if playlist is None:
        try:
            info = await loop.run_in_executor(None, btt.get_video_info, req.url.strip())
        except Exception as e:
            raise HTTPException(400, f"获取视频信息失败：{e}")

        duration_sec = info.get("duration") or 0
        h, r = divmod(int(duration_sec), 3600)
        m, s = divmod(r, 60)
        dur_str = f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"
        views = info.get("view_count") or 0
        views_str = f"{views / 10000:.1f}万" if views > 10000 else str(views)
        uploader = info.get("uploader") or ""

        return {
            "type": "single",
            "title": info.get("title", "未知视频"),
            "author": uploader,
            "authorAvatar": uploader[:1].upper() if uploader else "?",
            "duration": dur_str,
            "views": views_str,
            "cover": "gradient-1",
            "uploadDate": (info.get("upload_date") or "")[:10],
        }
    else:
        episodes = [
            {
                "idx": e["index"],
                "title": e["title"],
                "url": e["url"],
                "duration": "--:--",
                "selected": e["index"] <= 5,
            }
            for e in playlist["entries"]
        ]
        return {
            "type": "playlist",
            "title": playlist["title"],
            "author": "",
            "authorAvatar": "P",
            "totalDuration": f"{len(episodes)} 集",
            "totalViews": "",
            "cover": "gradient-3",
            "episodes": episodes,
        }


@app.post("/api/convert")
async def api_convert(req: ConvertRequest):
    """提交转换任务，立即返回 job_id，后台异步执行"""
    if not req.urls:
        raise HTTPException(400, "urls 不能为空")

    job_id = uuid.uuid4().hex[:8]
    jobs[job_id] = {"status": "running", "logs": [], "result": None, "error": None}

    asyncio.create_task(_run_job(job_id, req.urls))
    return {"job_id": job_id}


@app.get("/api/stream/{job_id}")
async def api_stream(job_id: str):
    """SSE：实时推送转换日志，任务完成时发送结果"""
    if job_id not in jobs:
        raise HTTPException(404, "任务不存在")

    async def event_gen():
        last = 0
        while True:
            job = jobs.get(job_id)
            if not job:
                break
            logs = job["logs"]
            if len(logs) > last:
                for msg in logs[last:]:
                    payload = json.dumps({"type": "log", "msg": msg}, ensure_ascii=False)
                    yield f"data: {payload}\n\n"
                last = len(logs)

            status = job["status"]
            if status == "done":
                payload = json.dumps({"type": "done", "result": job["result"]}, ensure_ascii=False)
                yield f"data: {payload}\n\n"
                return
            elif status == "failed":
                payload = json.dumps({"type": "error", "msg": job.get("error", "未知错误")}, ensure_ascii=False)
                yield f"data: {payload}\n\n"
                return

            await asyncio.sleep(0.3)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/result/{job_id}")
async def api_result(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "任务不存在")
    if job["status"] != "done":
        raise HTTPException(400, f"任务未完成，当前状态：{job['status']}")
    return job["result"]


@app.post("/api/upload-cookies")
async def api_upload_cookies(file: UploadFile = File(...)):
    """上传 cookies.txt 用于 B 站鉴权"""
    content = await file.read()
    COOKIE_PATH.write_bytes(content)
    btt.BILI_COOKIE_FILE = str(COOKIE_PATH)
    return {"size": len(content)}


@app.get("/api/cookie-status")
async def api_cookie_status():
    exists = COOKIE_PATH.exists()
    return {"uploaded": exists}


# ── 后台任务 ──────────────────────────────────────────────────────────────────

async def _run_job(job_id: str, urls: list[str]):
    loop = asyncio.get_event_loop()

    def log(msg: str):
        jobs[job_id]["logs"].append(str(msg))

    if COOKIE_PATH.exists():
        btt.BILI_COOKIE_FILE = str(COOKIE_PATH)

    # 云端用 base/small 节省内存，本地可以用 medium
    whisper_model = os.environ.get("WHISPER_MODEL", "base")

    last_error = [""]

    def do_convert():
        result = None
        for url in urls:
            try:
                r = btt.run(
                    url=url,
                    output_base=str(OUTPUT_DIR),
                    model_size=whisper_model,
                    log_cb=log,
                    upload_feishu=False,
                )
                if r and result is None:
                    result = r
            except Exception as e:
                msg = str(e)
                last_error[0] = msg
                log(f"✗ 处理失败：{msg}")
        return result

    try:
        result = await loop.run_in_executor(None, do_convert)
        if result is None:
            err_detail = last_error[0] or "未能生成教程"
            jobs[job_id]["error"] = f"转换失败：{err_detail}"
            jobs[job_id]["status"] = "failed"
        else:
            jobs[job_id]["result"] = result
            jobs[job_id]["status"] = "done"
    except Exception as e:
        jobs[job_id]["error"] = str(e)
        jobs[job_id]["status"] = "failed"


# ── 关键帧图片静态服务 ──────────────────────────────────────────────────────────

class FrameFiles(StaticFiles):
    async def get_response(self, path, scope):
        if Path(path).suffix.lower() not in {".jpg", ".jpeg", ".webp", ".png", ".gif"}:
            raise HTTPException(status_code=404)
        return await super().get_response(path, scope)


app.mount("/files", FrameFiles(directory=str(OUTPUT_DIR)), name="files")

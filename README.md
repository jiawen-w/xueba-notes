# 学霸笔记

前端保留在根目录，后端来自 [xueba-backend](https://github.com/jiawen-w/xueba-backend)，集中在 backend/。现有线上 API 地址保持不变。

## 本地运行

在 backend/ 下执行以下命令，使用 Python 3.11，并提前安装 FFmpeg。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn main:app --port 8000
```

在另一终端从仓库根目录运行 `python3 -m http.server 8080 --bind 127.0.0.1`，访问 http://127.0.0.1:8080 。本地前端自动连接 8000 端口，健康检查使用 /health。转换任务需要后端环境变量 AI_API_KEY。可在加载 data.jsx 前设置 window.XUEBA_API_URL 覆盖地址。

## 部署

静态站点继续使用根目录。Render 或 Railway 切换到此仓库时将服务根目录设为 backend/，保留原环境变量。只将密钥和登录文件保存在服务端。独立部署前请限制上传 Cookie 等管理接口的访问权限。

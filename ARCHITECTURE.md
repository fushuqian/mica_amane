# Mica Amane 架构与改进清单

> 基于 `master`（提交 `3b959d9`）通读代码后的整理，2026-12-01。
> 第一轮已完成 P0-1、P0-2、P0-4、P0-5，并补了后端测试与 CI；P0-3、P0-6 仍待处理。

## 1. 项目定位

把两个上游服务打进一个 Docker 容器：

| 组件 | 作用 | 上游 |
|---|---|---|
| amane | 影库刮削与元数据 Web 服务 | <https://github.com/sqzw-x/amane> |
| mihomo | Clash 代理内核 | <https://github.com/MetaCubeX/mihomo> |
| console | 本项目自研的统一配置页（FastAPI + 原生 JS） | 本仓库 |

设计约束（见 `RULES.md`）：

- 一个镜像、三个进程，容器内通过 `127.0.0.1` 互通。
- 只对外暴露配置页 `8088` 与 amane `8000`；代理 `7890`、Clash API `9090` 不映射到宿主机。
- 上游不 fork、不改源码，只使用官方镜像/发布产物。
- 首次启动免密进向导，完成后启用登录保护。

## 2. 运行拓扑

```
宿主机
├── :8088  配置页 console ──────────────┐
├── :8000  amane Web/API ───────────────┤   （compose 可改成 9950 / 9951 等）
│                                       │
└── 容器 mica-amane（supervisord, root）│
    ├── mihomo   appuser  :7890 mixed / :9090 Clash API（仅容器内）
    ├── amane    appuser  :8000
    └── console  appuser  :8088
          │
          ├── HTTP → 127.0.0.1:8000  amane API
          ├── HTTP → 127.0.0.1:9090  mihomo API（Bearer secret）
          ├── Unix socket → /run/supervisor.sock（启停 mihomo）
          └── HTTPS → GitHub（检查/下载更新）
```

可选 `public` profile 由 Caddy 反代：

```
Internet → Caddy :80/:443
            ├── amane.<domain> → stack:8000（Basic Auth）
            └── panel.<domain> → stack:8088（console 自己鉴权）
```

## 3. 目录与数据

### 3.1 代码目录

```
console/
├── app/
│   ├── main.py          FastAPI 入口、鉴权中间件、全部 HTTP 路由
│   ├── clients.py       amane/mihomo HTTP 客户端、订阅下载、supervisor XML-RPC
│   ├── config_store.py  YAML/JSON 持久化、PBKDF2 凭据、路径常量
│   └── updater.py       GitHub 检查更新、console 热替换、mihomo 二进制替换
├── static/
│   ├── index.html       控制台首页（卡片 + 舞台面板 + 向导）
│   ├── updates.html     更新页
│   ├── settings.html    设置页（头像裁剪、账号）
│   ├── login.html       登录页
│   ├── app.js           首页交互
│   ├── onboarding.js    6 步向导
│   ├── settings.js      设置页交互
│   ├── updates.js       更新页交互
│   ├── account.js       顶栏账号菜单/头像
│   ├── theme.js         明暗主题
│   ├── mica-ui.css      设计令牌与基础组件
│   └── style.css        业务样式
docker/
├── entrypoint.sh        生成密钥、迁移旧数据、补 geo、chown、导出环境变量
├── supervisord.conf     三个 program + Unix socket RPC
├── start-console.sh     优先加载 /data/app/console（热更新版本）
├── start-mihomo.sh      优先加载 /data/mihomo/bin/mihomo（热更新内核）
└── Caddyfile            可选公网反代
Dockerfile               多阶段拼接 amane / mihomo / geo 数据
compose*.yaml            拉镜像 / 本地构建 / NAS 图形界面三种模板
deploy.sh                一键部署脚本
```

### 3.2 `/data` 持久化布局

```
/data
├── amane/                     amane 数据库、token、插件
├── app/console/               console 热更新版本（有 .ready 时优先）
├── update/state.json          已安装的热更新版本记录
└── mihomo/
    ├── config.yaml            唯一 mihomo 配置（订阅写到这里）
    ├── config.yaml.bak        上次成功配置的备份（热加载失败自动回滚）
    ├── clash_secret           自动生成的 Clash API 密钥（0600，界面不展示）
    ├── credentials.json       控制台账号（PBKDF2-SHA256，0600）
    ├── onboarded.json         向导完成标记
    ├── service.json           mihomo 期望运行状态
    ├── blocked_nodes.json     节点屏蔽名单（仅前端使用，见问题 P0-3）
    ├── settings.json          amane 对外端口等控制台设置
    ├── session.key            登录 cookie 的 HMAC 密钥（0600）
    ├── avatar                 头像原图（≤512KB）
    ├── bin/mihomo             热更新内核（存在时优先）
    └── geoip.dat / geoip.metadb / GeoSite.dat
```

## 4. 控制台代码结构

### 4.1 后端

| 文件 | 职责 | 规模 |
|---|---|---|
| `main.py` | 应用创建、鉴权/静态缓存中间件、登录/登出、状态、向导、账号、头像、amane 代理/Token、mihomo 模式/节点/订阅/配置、更新入口 | ~740 行 |
| `clients.py` | 封装 amane 与 mihomo 的 HTTP 调用；订阅下载（先走容器内 SOCKS，再直连）；通过 Unix socket 调 supervisor XML-RPC | ~176 行 |
| `config_store.py` | `/data/mihomo` 下的 YAML/JSON 读写；`normalize()` 校验并补齐关键字段；PBKDF2 凭据 | ~220 行 |
| `updater.py` | GitHub API/Release/tarball 下载；console 源码热替换；mihomo 二进制替换；更新状态 | ~340 行 |

后端没有数据库，所有状态都是 `/data` 下的文件；写 JSON/YAML 使用「临时文件 + `os.replace`」的原子替换。

### 4.2 鉴权模型

优先级：`credentials.json` > `CONSOLE_PASSWORD` 环境变量 > 无（首次免密）。

- 首次免密时 `auth_guard` 直接放行所有请求，由向导完成账号设置。
- 登录页 `POST /login` 校验后签发 7 天 HMAC cookie（`mica_session`，HttpOnly / SameSite=Lax）。
- Basic Auth 保留给脚本和第三方工具。
- `/api/*` 未登录返回 401 JSON；页面请求 303 跳 `/login`。
- `/static/*`、`/healthz`、`/api/setup/state`、`/login`、`/logout` 免鉴权。

### 4.3 首次向导

`/api/setup/state` 返回 `needs_onboarding`（即 `onboarded.json` 不存在）。前端 `onboarding.js` 在页面加载时若需要则自动打开 6 步向导：

1. 欢迎与安全提示
2. 环境自检（登录保护 / mihomo / amane）
3. 导入订阅
4. 开启 amane 出网代理
5. 查看/复制 amane Token
6. 设置管理员账号密码

### 4.4 mihomo 配置生命周期

```
entrypoint.sh
  └─ 首次生成最小 config.yaml，写入/同步 secret
console 启动
  └─ service.json 为 false 时尝试 stop mihomo（恢复上次关闭状态）
导入订阅 / 保存 YAML
  └─ config_store.normalize()  校验 YAML、强制 external-controller/mixed-port/allow-lan、覆盖 secret
  └─ 写候选文件 .candidate-*.yaml
  └─ mihomo -t -d /data/mihomo -f <candidate>   语义校验（镜像内无内核时跳过）
  └─ 备份 config.yaml → config.yaml.bak
  └─ 候选文件替换 config.yaml
  └─ PUT /configs?force=true   让 mihomo 热加载
       ├─ 成功：保留备份
       └─ 失败：重启内核再试；仍失败则把 config.yaml.bak 恢复为 config.yaml 并重新加载
```

### 4.5 更新流程

- `GET /api/updates` 并行查：本仓库默认分支最新 commit、mihomo 最新 release、amane 最新 release。
- **console**：下载 `https://github.com/<repo>/archive/<sha>.tar.gz`，只取 `console/`，依赖变化时 `pip install`，替换 `/data/app/console` 并写 `.ready`，然后 `supervisorctl restart console`。
- **mihomo**：下载 `mihomo-linux-amd64-<tag>.gz`，解压后写入 `/data/mihomo/bin/mihomo`，重启内核。
- **amane**：只能随镜像更新。

### 4.6 前端页面

| 页面 | 入口 | 主要功能 |
|---|---|---|
| 控制台 `/` | 顶栏「控制台」 | amane/mihomo 状态卡、端口、Token、代理开关、服务开关、模式、节点、订阅 |
| 更新 `/updates` | 顶栏「更新」 | 版本检查、逐项更新 |
| 设置 `/settings` | 头像菜单「设置」 | 头像裁剪上传、修改账号密码 |
| 登录 `/login` | 未登录跳转 | 表单登录 |

主题由 `theme.js` 写入 `localStorage['mica.theme']`，`account.js` 负责顶栏二级菜单。

## 5. 构建、发布与部署

- `Dockerfile` 多阶段：`metacubexd-server` 取 mihomo 二进制、`sqzw-x/amane` 取 `/app`、`alpine` 下载 geo 数据，最终基于 `python:3.14-slim`。
- `docker/supervisord.conf` 以 root 运行 supervisor，三个子进程以 `appuser`（UID/GID 1000）运行；通过 Unix socket + `chown=appuser` 让 console 能启停 mihomo。
- `.github/workflows/publish.yml`：推 `master`（console/docker/Dockerfile/compose 变更）与每周一定时构建 `linux/amd64`，推送 `kenzong/mica-amane:latest` 和 commit tag。
- 三种部署方式：
  - `compose.yaml`：拉已发布镜像，端口由 `.env` 控制。
  - `compose.pull.yaml`：NAS 粘贴模板，固定 `9950/9951`。
  - `compose.nas.yaml` / `compose.build.yaml`：本地源码构建。

## 6. 本地开发

本机（WSL）没有 Docker，因此当前只能直接跑 console 后端：

```bash
# 标准环境
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt

# 若系统缺 ensurepip（本机就是），用 get-pip 兜底：
# python3 -m venv --without-pip .venv
# .venv/bin/python /tmp/get-pip.py

mkdir -p /tmp/opencode/mica-data
CONSOLE_DATA_DIR=/tmp/opencode/mica-data \
CLASH_SECRET=devsecret \
PYTHONPATH=console \
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 18088

# 测试
.venv/bin/python -m pytest -q
```

已验证：

- `GET /healthz` → 200 `{"status":"ok"}`
- `GET /` → 200 HTML
- `GET /api/status` → amane/mihomo 均离线但接口正常降级

没有 amane/mihomo/supervisor 时，代理、节点、服务开关相关接口会返回 502/503，属于预期。要做完整联调需要 Docker 或分别启动上游进程。

## 7. 现状评估

做得好的地方：

- 单容器 + supervisor 的进程模型清晰，端口暴露符合最小化原则。
- 首次免密 → 向导 → 强制登录的路径完整，凭据只存 PBKDF2 哈希。
- 配置文件采用原子替换，密钥自动生成并每次启动同步，避免手填导致的 401。
- 更新功能覆盖 console 与 mihomo，且有失败回滚目录（console）。
- UI 有设计令牌与明暗主题，基础响应式已具备。
- 经验记录（`MEMORIES.md`）质量高，很多坑有据可查。

主要短板：

- ~~**配置写入缺少语义校验与回滚**，一次坏配置可能把 mihomo 弄停。~~ 第一轮已补上 `mihomo -t` 校验与 `.bak` 自动回滚。
- **节点屏蔽只是前端隐藏**，并没有真正阻止内核使用被屏蔽节点。
- **订阅能力偏弱**：不保存订阅地址，不能刷新/定时更新，导入会覆盖整份配置。
- **没有自动化测试与静态检查**，CI 只构建镜像。第一轮已补后端测试与 `ci.yml`，lint/类型检查仍待补。
- **文档与实现有漂移**（Basic Auth、向导入口、端口模板）。

## 8. 改进清单

### P0：正确性与安全问题（建议优先）

| 编号 | 问题 | 位置 | 影响 | 建议 |
|---|---|---|---|---|
| P0-1 ✅ | 保存配置前只做 YAML 语法校验，没有语义校验，也没有失败回滚 | `main.py:_apply_mihomo_config`、`config_store.save` | 订阅里一个非法字段就可能让 mihomo 反复重启失败，控制台无法恢复 | 写入前用 `mihomo -t -f <candidate>` 测试；保留 `config.yaml.bak`；热加载/重启失败自动恢复旧文件并再次加载（已完成） |
| P0-2 ✅ | `normalize()` 只 `setdefault` 端口和控制器，订阅自带的 `mixed-port` / `external-controller` 会保留 | `config_store.normalize` | 订阅写 `mixed-port: 7891` 后，amane 仍指向 `7890`；写别的控制器端口后 console 连不上 | 强制 `mixed-port: 7890`、`external-controller: 0.0.0.0:9090`、`allow-lan: false`（已完成） |
| P0-3 | 节点屏蔽只在前端过滤，没有写进 mihomo 配置 | `app.js:renderNodes`、`main.py:mihomo_set_blocked` | URLTest/Fallback 仍可能选中“已屏蔽”节点，用户以为已生效 | 屏蔽时重写配置：从所有 `proxy-groups[].proxies` 移除该节点，必要时切换当前选中项；恢复时重新导入订阅或保留原始节点表 |
| P0-4 ✅ | NAS 模板 `AMANE_PUBLIC_PORT: "8000"` 与端口映射 `9951:8000` 不一致 | `compose.pull.yaml`、`app.js:updateLinks` | 默认部署点「进入 amane」跳到 `NAS:8000`，实际服务在 `9951`，必须手动进卡片改端口 | 模板已改回 `AMANE_PUBLIC_PORT: "9951"`，与映射和文件头注释保持一致 |
| P0-5 ✅ | `GET /api/mihomo/yaml` 返回含 `secret` 的完整配置 | `main.py:get_yaml` | 与「密钥不在界面展示」的约定冲突；任何已登录会话都能拿到 Clash API 密钥 | GET 时把 `secret` 替换成 `***` 并返回 `secret_masked`；保存时 `normalize()` 会重新写入容器密钥（已完成） |
| P0-6 | 登录安全细节不足：cookie 未设 `Secure`、无失败限速、`/logout` 是 GET | `main.py:_issue_session`、`login_submit`、`logout` | HTTPS 反代下 cookie 可能经 HTTP 泄露；可被暴力破解；可被跨站强制登出 | 根据 `X-Forwarded-Proto` 设置 `Secure`；加简单的失败计数/延迟；`/logout` 改 POST 并加 CSRF 防护 |

### P1：功能完整性与可维护性

| 编号 | 问题 | 位置 | 影响 | 建议 |
|---|---|---|---|---|
| P1-1 | 订阅地址不持久化，导入直接覆盖整份 `config.yaml` | `main.py:import_subscription` | 无法一键刷新订阅；用户手改的 DNS/规则会丢 | 在 `settings.json` 保存订阅 URL、上次更新时间；导入前备份旧配置；增加「刷新订阅」 |
| P1-2 | 向导完成后无法重新打开 | `index.html` 无 `#open-wizard`，`onboarding.js` 绑定为空；README 第 130 行仍说顶栏可重开 | 用户想重跑向导只能删 `onboarded.json` | 在设置页或头像菜单加入「设置向导」入口；同步 README 与向导文案 |
| P1-3 | 移动端顶栏导航在 ≤1000px 直接隐藏，没有替代入口 | `mica-ui.css:718` | 手机/平板上无法进入「更新」页 | 加汉堡菜单或底部导航；至少把「更新」放进头像菜单 |
| P1-4 | 没有测试、没有 lint/类型检查，依赖全部 `>=` | `console/requirements.txt`、`.github/workflows/publish.yml` | 回归靠手测；镜像构建不可复现；升级依赖可能静默破坏 | 加 `pytest` + `httpx.ASGITransport` 覆盖鉴权/配置/更新；CI 增加 `ruff`、`compileall`；锁定依赖版本 |
| P1-5 | 模式切换、节点选择只改运行时，不写配置 | `main.py:mihomo_mode`、`mihomo_select` | 容器重启后回到 `config.yaml` 的默认模式和默认节点 | 把选择写进 `settings.json`，启动时恢复；或直接同步到配置 |
| P1-6 | Basic Auth 每个请求都算 200k 次 PBKDF2 | `config_store.verify_credentials` | 脚本/第三方工具走 Basic 时每个请求约 80ms | 对成功认证做短时缓存（如 5 分钟），或 Basic 场景降低迭代次数并记录版本 |
| P1-7 | 更新链路信任边界较宽：mihomo 二进制无校验，console 跟 master 最新提交 | `updater.py` | 上游/GitHub 被投毒或 master 有坏提交会直接影响运行；没有 UI 回滚 | 下载后校验 SHA256；console 改为跟随 release tag；更新页提供「回滚到镜像内置/上一版本」 |
| P1-8 | 大订阅下节点列表没有搜索、排序、分组过滤，测速最多 30 个且无提示 | `app.js:renderNodes`、`testNodes` | 几百个节点时很难用 | 加搜索框、延迟排序、按代理组过滤；测速分批并发并显示进度；去掉 30 个静默上限 |
| P1-9 | `/api/mihomo/config`、`/api/mihomo/yaml` 等接口当前前端未使用 | `main.py` | 增加攻击面和维护成本 | 确认无外部依赖后删除，或补上对应 UI 与文档 |

### P2：体验、性能与文档

| 编号 | 问题 | 位置 | 影响 | 建议 |
|---|---|---|---|---|
| P2-1 | 前端 `api()` / `toast()` / `escapeHtml()` 在 5 个 JS 文件里重复 | `static/*.js` | 改一处要改五处 | 抽出 `common.js`，各页面复用 |
| P2-2 | 死代码：`#link-amane-top`、`#global-status`、`#open-wizard` 已从 HTML 移除但 JS 仍在找 | `app.js`、`onboarding.js` | 容易误导后续开发 | 清理或恢复对应 UI |
| P2-3 | `config.yaml` 权限 0644，包含订阅节点凭据 | `config_store.save` | 同机其他用户可读 | 改为 0600/0640（mihomo 与 console 都是 appuser） |
| P2-4 | 每次启动 `chown -R appuser:appuser /data` | `entrypoint.sh` | amane 数据库/资源很大时启动慢 | 只 chown 必要路径，或用 `find -user` 过滤 |
| P2-5 | 舞台/向导没有焦点陷阱、关闭后焦点不回位；向导完成时用 `hidden` 属性但 CSS 由 `.is-open` 控制 | `app.js:openStage`、`onboarding.js` | 键盘/读屏体验一般；异常时弹层可能不消失 | 加 `inert`、焦点循环、关闭恢复焦点；完成时调用 `closeWizard()` |
| P2-6 | 文档与实现漂移 | `README.md`、`RULES.md`、`compose.pull.yaml` | 新用户按文档操作会踩坑 | README 的 Basic Auth 改成登录页；RULES 第 4 条补充 `clash_secret` 文件；删除模板里过时的端口注释 |
| P2-7 | 固定 UID 1000，没有 PUID/PGID | `Dockerfile`、`entrypoint.sh` | 群晖等 NAS 用户需要手工 chown | 增加 `PUID`/`PGID` 启动参数（entrypoint 内 usermod/groupmod） |
| P2-8 | 镜像只构建 amd64，上游用 `latest`，不可复现 | `Dockerfile`、`publish.yml` | ARM NAS 无法用；重建结果可能变化 | 评估多架构；上游镜像固定 digest；构建时注入版本号并在页面展示 |
| P2-9 | healthcheck 只检查 console | `compose*.yaml`、`Dockerfile` | amane/mihomo 挂了容器仍显示 healthy | 保留 console 为存活探针，另加 `/api/status` 聚合展示（不要阻断容器启动） |

## 9. 建议迭代顺序

**第 1 轮（稳定性，1–2 天）✅ 已完成**

1. P0-1 配置校验 + 回滚（`mihomo -t` + `.bak` 恢复）
2. P0-2 强制关键端口/控制器
3. P0-4 修正 NAS 模板端口
4. P0-5 YAML 接口隐藏 secret
5. 补一组后端单测 + CI（`tests/`、`requirements-dev.txt`、`.github/workflows/ci.yml`）

**第 2 轮（真实可用，2–3 天）**

1. P0-3 节点屏蔽真正生效
2. P1-1 订阅 URL 持久化 + 刷新 + 配置备份
3. P1-5 模式/节点选择持久化
4. P1-2 向导重新入口
5. P1-3 移动端导航

**第 3 轮（工程化，持续）**

1. P1-4 测试/lint/依赖锁定
2. P1-7 更新校验与回滚
3. P1-8 节点列表搜索/排序/测速
4. P2 系列清理与文档同步

## 10. 测试建议

已落地 `tests/test_console.py`（17 项），覆盖：`normalize()` 强制字段、非法 YAML、secret 打码、YAML 接口不泄露密钥、热加载失败自动回滚、成功提交与备份、测试失败不改旧配置、登录成功/失败、开放重定向、未登录 401、订阅 URL 校验、健康检查、`mihomo -t` 测试结果解析。

后续可补的最小回归集：

- 鉴权：cookie 过期、Basic Auth、`next` 更多边界。
- 存储：并发写 `settings.json`、损坏 JSON、权限 0600。
- 更新：mock GitHub API 的 404/超时/超大文件；console 替换失败回滚；mihomo 二进制探测失败。
- 前端：向导 6 步、舞台打开/关闭、移动端 375px 布局、明暗主题持久化。

## 11. 需要确认的问题

1. `postgresql-client` 是否仍是 amane 运行所需？如果不是可以从镜像里去掉。
2. NAS 模板的 `9951` 是希望「开箱即用」还是「示例端口，必须改」？这决定 P0-4 的修法。
3. 是否还有外部脚本/工具依赖 `/api/mihomo/yaml` 和 `/api/mihomo/config`？决定是删除还是保留并打码。
4. 更新策略是否允许 console 继续跟 `master`？如果追求稳定，建议改为 release tag。

# 变更记录

## 2026-12-02

- 完成 A 路线本地 Docker 部署验证：用当前源码构建 `amane-stack:local`，全新 `data/` 启动后容器 healthy，supervisord 下 `amane` / `console` / `mihomo` 均为 RUNNING；`/healthz` 与 `/api/status` 正常，amane `0.31.0`、mihomo `v1.19.27` 在线；宿主机只发布 `8000` / `8088`，`7890` / `9090` 仅容器内监听。
- 实测通过：首启免密向导状态、表单登录与 cookie、未登录 401、amane 出网代理开关、mihomo 模式切换、YAML 接口 secret 打码、订阅导入及 `mixed-port` / `external-controller` / `allow-lan` / `secret` 强制覆盖、mihomo 服务开关、重启后配置持久化与三个进程自动恢复。测试后已恢复空向导与最小配置。
- 本地 Docker Hub 直连不可用时的构建办法：先从 DaoCloud 镜像拉取 `alpine:3`、`python:3.14-slim`、`docker/dockerfile:1` 并 tag 回原名，再执行 `docker compose -f compose.yaml -f compose.build.yaml build`；否则 BuildKit 会卡在拉取 Dockerfile frontend 或基础镜像。

## 2026-12-01

- 配置保存增加语义校验与自动回滚：写入前用 `mihomo -t -d <home> -f <candidate>` 测试候选配置；通过后先备份为 `config.yaml.bak` 再替换，热加载/重启仍失败时自动恢复旧配置并重新加载。无 mihomo 二进制的本地环境会跳过 `-t`，不阻塞开发。
- `config_store.normalize()` 改为强制写入 `mixed-port: 7890`、`external-controller: 0.0.0.0:9090`、`allow-lan: false`，避免订阅自带端口/控制器导致 amane 或配置页连不上内核。
- `GET /api/mihomo/yaml` 不再返回真实 `secret`，替换为 `***` 并返回 `secret_masked: true`；保存时仍由 `normalize()` 写入容器密钥。
- `compose.pull.yaml` 的 `AMANE_PUBLIC_PORT` 恢复为 `9951`，与 `9951:8000` 映射一致，「进入 amane」默认可用。
- 新增 `tests/` 后端测试（17 项，覆盖配置校验/回滚、secret 打码、登录、鉴权、订阅 URL 校验等）、`requirements-dev.txt`、`pytest.ini` 与 `.github/workflows/ci.yml`。
- 新增 `ARCHITECTURE.md`：整理运行拓扑、代码结构、鉴权/向导/配置/更新等关键流程，并给出 P0/P1/P2 改进清单与迭代顺序；README 增加入口链接。

## 2026-10-29

- NAS 纯镜像版模板 `compose.pull.yaml` 对齐实际部署：容器名 `mica-amane`、配置页 `9950:8088`、amane `9951:8000`，`AMANE_PUBLIC_PORT` 保持 amane 默认对外端口 `8000`（宿主端口不同则在配置页卡片里改端口）；`AMANE_SAFE_DIRS` 与卷挂载增加 `/downloads`，媒体路径保持占位；README 步骤同步。
- 取消手工配置 `CLASH_SECRET`：非 ASCII 的 secret（如 NAS 上照抄模板的「请替换为随机长串」）会让 `Authorization` 头编码失败，订阅导入报 `500 Internal Server Error`。现在 entrypoint 首次启动用 `python3 secrets.token_hex(32)` 生成密钥写入 `/data/mihomo/clash_secret`（0600），之后每次启动复用并同步覆盖 `config.yaml` 的 `secret` 行，内核与配置页始终一致；界面不展示密钥。
- `config_store.normalize()` 改为强制写入密钥（订阅里自带的 `secret` 会被覆盖），避免导入订阅后 401。
- 同步移除 `CLASH_SECRET` 的强制校验与相关提示：`.env.example`、`compose.nas.yaml`、`compose.pull.yaml`、`deploy.sh`（含 `gen_secret`）、README、IMPORTANT；向导环境自检去掉「CLASH_SECRET 是否为默认值」一项，`/api/setup/state` 不再返回 `clash_secret_default`。
- 设置页头像增加裁剪：选图后弹窗内可拖动选位置、滑块缩放（1–3 倍），确认后裁剪为 256×256 PNG 再保存；裁剪在浏览器完成，上传体积很小。
- 顶栏精简：去掉 ONLINE 状态、amane 跳转、设置向导、刷新、退出按钮，右侧改为用户头像；点击头像弹出菜单：设置 / 主题（二级菜单：迷雾=亮色、深沉=暗色）/ 退出登录。
- 新增设置页 `GET /settings`：可上传头像（PNG/JPEG/WEBP/GIF，≤512KB，存 `/data/mihomo/avatar`）与修改登录用户名/密码；改密码需验证当前密码，保存后当前会话不断开。
- 新增接口 `GET/POST /api/avatar`、`GET/POST /api/settings/account`；顶栏头像由 `/api/avatar` 提供，无头像时回退为用户名首字母。
- 主题切换仍写在 `localStorage['mica.theme']`，由 `theme.js` 的 `MicaTheme.set()` 驱动，与旧切换按钮共用同一存储键。
- 新增登录页，替代浏览器 Basic 认证弹窗：`GET /login` 表单页、`POST /login` 校验后写入 7 天 HMAC 签名 cookie（`mica_session`，HttpOnly/SameSite=Lax），未登录的页面请求 303 跳登录页，`/api/*` 仍返回 401 JSON；Basic 认证保留给脚本与第三方工具。
- 会话签名密钥持久化在 `/data/mihomo/session.key`（权限 600），容器重启后登录态不失效；新增 `/logout` 与顶栏「退出」。
- 顶栏新增导航「控制台 / 更新」，「更新」拆成独立页面 `GET /updates`（`updates.html` + `updates.js`），首页不再有「更新」卡片；检查更新、逐项升级与说明都在更新页。
- 静态资源 `/static/*` 允许免登录访问（登录页需要样式），其余路径仍需鉴权。
- 展开面板由底部升起改为视口居中显示。
- Hero 主标题文案改为「给小姐姐 / 一个温暖的家」。
- 卡片改为「点击展开」：卡片只保留图标、标题、状态胶囊、简述和底栏，点击卡片或「打开」从底部升起舞台面板（对齐 mica-home 的 stage 设计：模糊遮罩、大圆角、86vh 上限），详情控件移入面板后按需滚动。
- 移除原卡片内折叠逻辑与 `is-collapsed` / `.svc-toggle` / localStorage `folds`；改为打开时把卡片的 `.svc-body` 原节点移入舞台，关闭时归位，保留全部已绑定事件。
- mihomo 服务开关留在卡片底栏（点开关不会误触展开）；「进入 amane」移入 amane 详情，「检查更新」移入更新详情。
- 舞台支持 ✕、点击遮罩、Esc 关闭，卡片支持 Tab 聚焦 + Enter/空格打开。
- 验证：浏览器实测三卡等高（207.5px）、amane/mihomo 详情可打开、关闭恢复、开关不误触、无 console 报错；mihomo 详情面板宽 720px、高 517px，无需内部滚动。

- 配置页按 `MICA-UI.md` 规范重写布局：新增 Hero 区（`mh-eyebrow` + `mh-display` + `mh-lede` + 右侧 System 玻璃面板），卡片改用规范 `.mh-grid`（`auto-fill minmax(292px,1fr)`，桌面 3 列、≤1000px 逐级降为 2 列/单列）。
- 三张卡片结构统一为 `.mh-card__head` / `.mh-card__desc` / `.mh-card__foot`：mihomo 服务开关从卡片头移到卡片底栏，更新卡片的「检查更新」主按钮移入底栏。
- 更新卡片由自定义行改为规范 `.mh-table`（组件 / 当前 / 最新 / 操作）；空态改用 `.mh-empty`，提示统一为 `.mh-meta`。
- 状态类统一为 `.is-*`：向导自检 `is-ok` / `is-warn`；移除 `.hint` / `.wizard-text` / `.update-row` 等旧类。
- 间距与字号对齐规范刻度（区块 44、卡片间距 18、段内 14），`style.css` 保持零硬编码色值。
- 新增卡片指针光晕（`--mx` / `--my`），实现规范 §4.3。
- 字体按"纯系统回退"处理：不引外部 CDN、不放 woff2，依赖令牌里的 HarmonyOS/PingFang/雅黑/Consolas 回退链。
- 验证：独立容器挂载同一份静态文件，HTTP 200 且 `mh-display` / `hero__panel` / `mh-card__foot` 齐全；浏览器实测 3 列布局、明暗切换、卡片折叠正常，无控制台报错。
- 发布与本地更新：CI 构建 `2aa8793` 镜像成功，本地 `docker compose pull && up -d` 已切换新镜像；容器内 `/data/app/console` 为 10-28 的过期热更版本（旧界面），已移入 `/data/toberemoved/console-20261028`，配置页回落到镜像内置版本。
- 修复：地址栏带账号密码（`http://user:pass@host/`）时浏览器拒绝相对路径 fetch，导致每 10 秒弹「状态获取失败：…Request cannot be constructed from a URL that includes credentials」。前端改用 `location.origin` 拼绝对地址请求，凭据仍由浏览器按 realm 自动携带。
- 静态资源响应加 `Cache-Control: no-cache`，镜像更新后浏览器按 ETag 重新校验，不再出现改了界面却看到旧样式的情况。

## 2026-10-28

- 配置页整体改用 Mica UI 设计语言：令牌化配色、雾面玻璃面板、999px 胶囊顶栏、大圆角卡片、青绿强调色与光斑背景；新增 `mica-ui.css` 与 `theme.js`。
- 支持明暗双主题：跟随系统，用户选择持久化到 `localStorage['mica.theme']`，顶栏圆形按钮切换。
- 业务样式全部改用 `--mh-*` 令牌，`style.css` 中无硬编码色值；开关、节点 chip、向导弹层、Toast 均按组件规范重写。
- 保留原有全部功能：双卡片折叠、amane 端口设置、Token 显示/复制、代理开关、mihomo 服务开关、节点屏蔽、订阅、更新检查。

### 更新功能

- 配置页新增「更新」卡片：检查 GitHub 最新版本，程序本体与 mihomo 可一键更新；amane 显示「随镜像更新」。
- 程序本体走源码热更新：下载本仓库最新提交的 `console/` 到 `/data/app/console`，装齐依赖后写 `.ready` 标记并自动重启配置页（前端轮询 `/healthz` 后刷新）；失败自动回滚到旧目录。
- mihomo 走二进制替换：下载官方 release 的 `mihomo-linux-amd64-<tag>.gz`，解压校验版本后写入 `/data/mihomo/bin/mihomo`，重启内核生效；镜像内置二进制不动，删掉覆盖文件即回退。
- supervisor 配置改为启动脚本（`start-console.sh` / `start-mihomo.sh`），优先使用 `/data` 下的更新版本，否则回退镜像内置版本；`/opt/console` 与 venv 归 appuser，便于安装新依赖。
- 新增接口：`GET /api/updates`、`POST /api/updates/apply`（`panel` / `mihomo` / `amane`）。
- GitHub 访问支持代理：先试 `UPDATE_PROXY`，再试容器内 `127.0.0.1:7890`，最后直连；可选 `GITHUB_TOKEN` 提高 API 限额。
- 修复：热更新完成后配置页没能被拉起来（重启请求把自身进程杀掉，后续启动调用发不出去），改为脱离进程执行 `supervisorctl restart console`；顺带补上 `[supervisorctl]` 段与重复代理去重。
- 新增 GitHub Actions 工作流 `.github/workflows/publish.yml`：推送 `master` 时自动构建 `linux/amd64` 镜像并发布到 `kenzong/mica-amane:latest` 与 commit 标签（本机直推 Docker Hub 大层易超时，改由 CI 发布）。
- 部署改为 compose 拉取已发布镜像：`compose.yaml` 默认 `image: kenzong/mica-amane:latest`，源码构建用 `compose.yaml + compose.build.yaml` 覆盖；`deploy.sh` 默认 `docker compose pull && up -d`，需要本地构建加 `--build`。
- `publish.yml` 增加每周一 03:00 UTC 定时构建，用于跟随上游 amane 镜像更新。
- 修复：配置页「进入 amane」原先硬编码跳 `:8000`，宿主端口不同时打不开。改为按 `AMANE_PUBLIC_PORT`（compose 自动取自 `AMANE_PORT`）生成跳转地址与端口标签；公网反代仍可用 `PUBLIC_AMANE_URL` 覆盖。
- 配置页 amane 卡片新增「对外端口」输入框，手动填写后写入 `/data/mihomo/settings.json`，跳转地址与端口显示立即生效；优先级：手动设置 > `AMANE_PUBLIC_PORT` > 8000。
- 修复：全新部署且宿主机无外网时 mihomo 启动即 FATAL（`can't download MMDB`，遇到 `GEOIP` 规则直接退出）。镜像内置 `geoip.dat` / `geoip.metadb` / `GeoSite.dat`（构建时从 meta-rules-dat 下载），entrypoint 在数据目录缺文件时自动补齐。
- 修复：订阅导入/保存 YAML 时若 mihomo 不可达，自动重启内核后重试一次，并把真实原因回显到界面。
- 验证：容器内实测 mihomo v1.19.27 → v1.19.33（下载、解压、`-v` 校验、重启、`/api/status` 版本同步）；程序本体热更新后配置页 2 秒内自动恢复，`/api/updates` 显示当前提交与最新提交一致；`/api/updates` 正确比对三方版本并回报上游错误。

### mihomo 开关与 Token

- 首页 mihomo 卡片新增服务开关：关闭后停止 mihomo 内核，同时把 amane 出网代理清空；开启只恢复内核，不自动重新挂代理。
- 启停通过 supervisor XML-RPC 完成：supervisord 新增 `[unix_http_server]`（`/run/supervisor.sock`，chown appuser、chmod 0660）与 `[rpcinterface:supervisor]`；配置页以 appuser 身份调用，不需要额外权限。
- 关闭状态写入 `/data/mihomo/service.json`；容器重启后配置页启动时检测到「已关闭」会再次停掉被 supervisor 自动拉起的 mihomo。
- `/api/status` 新增 `services.mihomo.running`；内核被主动停止时不再探测 9090，避免每次刷新等 4 秒超时。前端在停止状态显示「已停止」，并禁用 amane 出网代理开关。
- amane 卡片新增 Token 区块：默认打码，可「显示 / 隐藏」，一键复制（非 HTTPS 环境自动回退 textarea 方案，避免 clipboard API 不可用）。
- 新增接口：`GET /api/mihomo/service`（返回 available/state/enabled）、`POST /api/mihomo/service`（`{"enabled": false}` 会先清代理再停内核）。
- 验证：真实容器内用 python:3.14-slim + supervisor 跑通 —— 关闭后 socket 进程 STOPPED、9090 端口关闭、假 amane 的 `network.proxy` 变为 null、`/api/status` 返回 `running:false`；重新开启后回到 RUNNING；`service.json` 正确写入。前端在 mock 页面验证开关、状态切换、Token 打码/显示/复制与折叠不误触，控制台无报错。

### 同日早前

- 首页卡片改为垂直排列：amane 在上、mihomo 在下；两张卡片标题栏可点击折叠/展开，状态记忆在浏览器 localStorage。
- Docker Hub 仓库说明已同步：短描述 + 完整 README（相对链接改为 GitHub 绝对地址）。
- 新增 `README.md`：项目说明、端口/目录、三种部署方式（NAS Compose / 一键脚本 / 源码构建）、环境变量表、首次向导、升级与常见问题。
- 镜像发布到 Docker Hub：`kenzong/mica-amane:latest`（linux/amd64，含 amane + mihomo + 配置页）。
- 新增 `compose.pull.yaml`：NAS 纯镜像版，不需要代码与构建，粘贴即可启动。
- 新增 `compose.nas.yaml`：NAS 图形界面（飞牛 fnOS / 群晖 / 威联通）可直接粘贴的 Compose，环境变量内嵌、端口与媒体路径可在界面里改。
- 新增 `deploy.sh` 一键部署：自动生成 `.env` 与随机 `CLASH_SECRET`、创建数据/媒体目录、端口占用检查、可选构建代理、启动并等待健康；支持 `--amane-port` / `--panel-port` / `--media-dir` / `--proxy` / `--no-build`。
- compose 端口改为可配置：`${AMANE_PORT:-8000}`、`${PANEL_PORT:-8088}`；`.env.example` 增加对应变量。
- 验证：脚本在 Git Bash 下以 `--no-build` 实跑通过，健康检查走 `/healthz`。
- 新增首次登录配置向导：环境自检 → 导入订阅 → amane 出网代理 → Token 与入口 → 设置管理员账号；完成后写 `/data/mihomo/onboarded.json`，顶栏「设置向导」可重开。
- 首次免密：`CONSOLE_PASSWORD` 留空时全站免鉴权，仅用于进入向导；向导设置密码后立即启用 Basic Auth。
- 登录凭据支持文件存储：`/data/mihomo/credentials.json` 只存 PBKDF2-SHA256 哈希（20 万次迭代、随机盐、权限 600），优先于环境变量密码。
- 新增接口：`GET /api/setup/state`（免鉴权）、`POST /api/setup/credentials`、`POST /api/setup/complete`。
- `entrypoint.sh` 不再强制要求 `CONSOLE_PASSWORD`；`.env.example` 改为可留空。
- 验证：全新安装免密进入 → 设置账号 → 旧会话 401、新凭据 200、重启后保持；已有环境密码的部署可「沿用当前密码完成」。
- **移除 metacubexd**：supervisor 直接托管 `mihomo -d /data/mihomo -f /data/mihomo/config.yaml`；Dockerfile 不再拉取 Node 与 `/opt/mcx-app`，镜像变小。
- 配置持久化：首页订阅直接写入 `/data/mihomo/config.yaml`，容器重启后仍生效（已实测：导入测试订阅→重启→节点保留）。
- 首次启动自动从旧的 `/data/metacubexd` 迁移配置、屏蔽名单与 geo 数据，旧目录保留未删。
- 端口收敛：不再映射 `8080`、`9090`，宿主只开 `8000`、`8088`。
- 首页去掉 metacubexd 卡片，改为 amane / mihomo 双卡片；`/api/status` 不再探测 metacubexd。
- `.env.example` 删除 `CONTROL_TOKEN`、`DEFAULT_BACKEND_URL`、`PUBLIC_METACUBEXD_URL`；Caddyfile 删除 `dex.*` 段。
- 配置页首页改版：去掉「总览 / Mihomo / 关于」标签页，改为卡片式布局，运行状态与基础设置同卡片展示。
- amane 卡片：出网代理改为开关，显示当前 proxy 值；后端 `POST /api/amane/proxy` 支持 `enabled` 开关，新增 `GET /api/amane/config` 读取当前值。
- mihomo 卡片：新增模式切换（rule/global/direct，`POST /api/mihomo/mode`）、当前节点选择与测速、订阅导入。
- 新增节点屏蔽：`GET/POST /api/mihomo/blocked`，名单存 `/data/mihomo/blocked_nodes.json`，被屏蔽节点从首页候选列表隐藏。
- 移除首页 YAML 编辑器与「关于」页。
- 验证：三服务状态、amane 代理读写、模式切换、屏蔽/恢复、订阅导入与重启持久化均通过。

## 2026-10-27

- 初始化项目结构：单容器整合 amane / mihomo / metacubexd。
- 新增 `Dockerfile`：多阶段抽取官方镜像产物，落到 Debian + Python 3.14 运行层。
- 新增 `docker/supervisord.conf`、`docker/entrypoint.sh`：托管 metacubexd、amane、配置页三个进程。
- 新增 `compose.yaml`、`.env.example`：端口映射（不含 7890）、卷、健康检查、可选 Caddy 反代。
- 新增配置页 `console/`：状态总览、amane Token/代理设置、mihomo 订阅/配置/节点管理。
- 新增 `docker/Caddyfile`：可选公网 HTTPS 路径反代（`public` profile）。
- 构建：apt 源改用阿里云镜像、pip 改用阿里云 PyPI，规避 `deb.debian.org` 超时。
- 修复：mihomo `PUT /configs` 只允许其 home（`/data/metacubexd`）下的路径，配置页 YAML 改存 `/data/metacubexd/console/mihomo.yaml`。
- 验证通过：容器 healthy；8000/8080/8088/9090 正常，7890 未映射；amane 代理设置、订阅导入与热加载、重启持久化均通过。
- 新增 `SUB_USER_AGENT`（默认 `mihomo.party/v2.0.4 (clash.meta)`），适配按 UA 放行的机场。
- 修复 mihomo 内核启动失败：`geoip.metadb` / `GeoSite.dat` 自动下载被截断，已用 jsdelivr 的有效数据替换。
- 配置页调整：amane 面板只保留「进入 amane」按钮；一键设置 amane 出网代理移到 Mihomo 页并改用 HTTP 协议（`http://127.0.0.1:7890`）。

# KK Player 产品使用说明书（AI 执行版）

> 面向 AI 的快速理解与自动执行手册。目标：让 AI 读完本文后，能准确定位功能、修改代码、同步文档并交付。

## 0. 一句话定位

KK Player 是 Windows 本地视频播放器。核心能力是视频播放、关键帧书签、视频库管理、播放列表、自动更新，以及「图文模式」：把关键帧自动截图、编辑备注、编辑截图，并导出/导入单文件 HTML 说明书。

---

## 1. AI 必读顺序

开始任何任务前，按此顺序读取：

1. `CLAUDE.md`：开发规则、测试同步、 changelog、依赖真实性、提交约束
2. `AI使用说明书.md`：本文件，产品能力地图和自动化协议
2. `test-cases.md`：用户可验证行为
3. `changelog/2026-12-15.md`：最近版本变更
4. `版本说明.html`：产品版本与已知问题
5. 与目标功能相关的 `src/*.py`：只读相关文件，避免全量重写

注意：`CLAUDE.md` 第 81–92 行的 React/Vite/Express 架构是模板残留，与本项目无关，不要按它理解项目。

---

## 2. 产品能力地图

| 用户能力 | 入口 | 主要文件 |
|---|---|---|
| 播放本地视频 | 打开视频 / 拖放 / 命令行 | `src/main.py`, `src/main_window.py`, `src/mpv_widget.py` |
| 播放控制 | 底部控制栏 | `src/controls_overlay.py`, `src/progress_bar.py` |
| 关键帧管理 | 播放进度条标记、控制栏按钮 | `src/keyframe_manager.py`, `src/progress_bar.py` |
| 视频库与播放列表 | 左侧栏 | `src/video_library.py`, `src/playlist_view.py`, `src/playlist_sidebar.py`, `src/video_scanner.py` |
| 主题切换 | 左侧设置 | `src/theme.py`, `src/playlist_sidebar.py` |
| 自动更新 | 左侧设置 → 检查更新 | `src/updater.py`, `src/update_dialog.py`, `src/version.py` |
| 图文模式 | 控制栏「图文模式」 | `src/graphic_mode_dialog.py` |
| 图文导出 | 图文模式右上「导出 HTML 说明书」 | `src/graphic_exporter.py` |
| 图文导入 | 图文模式右上「导入 HTML」 | `src/graphic_importer.py` |
| 粘贴列表导入 | 图文模式右上「粘贴列表」 | `src/text_import.py`, `src/graphic_mode_dialog.py` |
| 截图编辑 | 图文卡片「编辑截图」 | `src/screenshot_editor.py`, `src/annotation/`（复用 Snipdraw 标注组件，MIT） |
| 测试 | `tests/` | `tests/test_graphic_exporter.py`, `tests/test_text_import.py`, `tests/test_annotation_editor.py`, `tests/test_shot_cleanup.py` |

---

## 3. 关键业务概念

| 概念 | 定义 | AI 注意事项 |
|---|---|---|
| 关键帧 | 视频时间点，单位秒 | 用时间点作为唯一 ID，不能按序号绑定数据 |
| 备注 | 某个关键帧的文字说明 | 存 `data/keyframes.json`，与关键帧同时间绑定 |
| 原始截图 | mpv 按关键帧时间截取的图片 | 路径按时间点生成，不按列表序号 |
| 编辑截图 | 截图编辑后的图片 | 单独存 `*_edited.jpg`，不能覆盖原图 |
| 图文卡片 | 右侧逐行展示单元 | 左截图、右备注，同编号、同时间 |
| HTML 说明书 | 单文件导出结果 | 图片 base64 内嵌，备注转义，表格左图右文 |
| manifest | HTML 内的 JSON 元数据 | 导入时优先读取，旧 HTML 再回退解析表格 |

---

## 4. 当前产品版本

- `src/VERSION`：`1.0.8`
- 状态：已发布
- 服务端发布清单：`1.0.8`
- 发版命令：`bash server/publish.sh`
- 发版前不要宣称用户端已收到新版本

---

## 5. 图文模式用户流程

AI 遇到图文模式相关需求时，按以下流程理解。

1. 用户打开视频，点击底部控制栏「图文模式」。
2. 弹窗打开为分屏工作台：
   - 左侧：视频预览、播放/暂停、上一帧/下一帧、时间轴、关键帧列表、添加/删除关键帧
   - 右侧：逐行关键帧卡片
3. 每张卡片：
   - 左侧：该关键帧截图 + 「编辑截图」
   - 右侧：同关键帧备注 + 「保存备注」
   - 头部显示：`KF 编号`、时间、截图状态、备注状态、对应链路
4. 点击时间轴关键帧，只高亮并定位对应卡片。
5. 编辑备注后点击「保存备注」，只保存该关键帧。
6. 点击「编辑截图」进入截图编辑器，保存后卡片显示「截图已编辑」。
7. 点击「导入 HTML」可把已导出说明书还原为图文卡片。
8. 点击「导出 HTML 说明书」生成单文件 HTML。

---

## 6. 截图编辑器用户流程

1. 在图文卡片点击「编辑截图」。
2. 选择工具：选择、箭头、方框、圆形、自由笔、文字、高亮、遮罩、裁剪。
3. 在截图上拖动或点击完成编辑。
4. 可撤销、重做、恢复原图。
5. 点击「保存编辑」：编辑图回写当前关键帧卡片。
6. 点击「取消」：不修改卡片。

限制与规则：

- 原图与编辑图分离保存。
- 导出 HTML 使用当前卡片显示的图片。
- 截图尺寸不匹配时按比例显示，不拉伸。
- 截图损坏时阻止编辑。
- 未保存编辑切换或关闭时应提醒。

---

## 7. 导入导出契约

### 导出

文件：`src/graphic_exporter.py`

输出要求：

- 单文件 HTML
- 图片 base64 内嵌
- 表格左列截图，右列备注
- 顶部可切换：截图大小（大/中/小）、仅看图片（隐藏备注与图注，改为网格并可选 2/3/4/5 列）、夜间模式
- 顶部搜索框按备注关键词过滤截图行
- 备注必须转义
- 每个时间点对应一行
- 内嵌 `graphic-manifest` JSON
- 表格行带 `data-time`

### 导入

文件：`src/graphic_importer.py`

解析顺序：

1. 优先读取 `graphic-manifest`
2. 再读取表格 `data-time`
3. 旧文件回退读取 `figcaption`
4. `<br>` 还原为换行
5. base64 图片还原为本地文件
6. 相同时间点覆盖旧截图和备注

禁止：

- 按截图序号绑定备注
- 只导入截图目录而没有时间映射
- 用 HTML 正则大范围替换替代解析器

---

## 8. 数据文件

| 文件 | 位置 | 用途 |
|---|---|---|
| `data/keyframes.json` | 运行时生成 | 关键帧与备注 |
| `data/settings.json` | 运行时生成 | 设置、主题、更新配置 |
| `data/graphic_shots/` | 运行时生成 | 原始截图与编辑截图 |
| `src/VERSION` | 源码 | 本地版本号 |
| `server/releases/latest.json` | 服务端 | 发布版本清单 |

AI 修改数据格式时，必须同步修改：

- 对应 manager
- 导入导出
- 测试
- `test-cases.md`
- `changelog/YYYY-MM-DD.md`

---

## 9. AI 自动工作协议

当用户要求改功能时，必须按此顺序执行：

1. **判定类型**
   - 新功能 / Bug 修复 / 文档 / 原型 / 测试 / 打包 / 发版
2. **读取上下文**
   - 先读 `CLAUDE.md`
   - 再读本文件
   - 再读 `test-cases.md`
   - 再读与本任务直接相关的源码文件
3. **最小改动**
   - 只改相关文件
   - 不大范围重构
   - 不重写用户已有大文件
4. **真实依赖**
   - 复用 PySide6、python-mpv、bsdiff4
   - 禁止 Mock、Stub、假实现
5. **同步交付**
   - 更新测试
   - 更新 `test-cases.md`
   - 更新 `changelog/YYYY-MM-DD.md`
   - 涉及功能版本时更新 `src/VERSION` 和 `版本说明.html`
6. **验证**
   - 语法检查
   - 单元测试
   - 检查新增文件是否被引用
7. **汇报**
   - 用中文
   - 简短说明完成了什么
   - 标注外部依赖
   - 说明未验证项

---

## 10. 常用命令

```powershell
# 运行程序
python src/main.py

# 开发自动重启
python dev.py

# 单元测试
python -m unittest discover -s tests -v

# 语法检查示例
python -m py_compile src/graphic_mode_dialog.py src/graphic_exporter.py src/graphic_importer.py src/screenshot_editor.py

# 打包
python -m PyInstaller build.spec --noconfirm

# 发版
bash server/publish.sh
```

---

## 11. 外部依赖

- **PySide6**：GUI、窗口、控件、绘图、文件对话框
- **python-mpv / libmpv-2.dll**：视频播放与关键帧截图
- **bsdiff4**：增量更新补丁
- **PyInstaller**：打包 exe
- **watchdog**：开发时自动重启

这些都是外部依赖，AI 不重写、不替换、不伪造其内部实现。

---

## 12. 已知风险与不要做的事

1. 不要在未确认情况下合并 `master` 或强制推送。
2. 不要按序号绑定关键帧、截图和备注。
3. 不要让 HTML 导出拆分截图文件和备注文件。
4. 不要用 Mock 假装测试通过。
5. 不要修改 `build.spec` 的 Qt 裁剪清单，除非明确处理打包问题。
6. 不要在 `src/main.py` 中把 `import mpv` 放到 DLL 路径设置之前。
7. 发版以 `src/VERSION` 和服务端 `latest.json` 为准。
8. 不要照搬 `CLAUDE.md` 第九节 React/Vite/Express 架构，那是模板残留。

---

## 13. 当前原型文件

| 文件 | 用途 |
|---|---|
| `prototype/graphic-mode-prototype.html` | 初版图文模式弹窗 |
| `prototype/graphic-mode-split-prototype.html` | 分屏工作台与逐行卡片 |
| `prototype/html-export-prototype.html` | HTML 说明书导出与导入编辑 |
| `prototype/screenshot-editor-prototype.html` | 截图编辑面板 |

修改真实功能前，先看对应原型，但以源码为最终事实。

---

## 14. 用户偏好

- 回复必须中文、简短、直接。
- 不输出长篇解释，除非用户明确要求文档。
- 每个回复先给结论或下一步动作。
- 涉及技术路径、方案设计、核心改动前先确认。
- 输出中标注外部依赖。

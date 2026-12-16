"""图文模式 HTML 说明书导出"""

import base64
import html
import json
import mimetypes
from datetime import datetime

from utils import format_time


def _image_src(path: str) -> str:
    """把截图编码为内嵌图片，保证 HTML 单文件可用"""
    with open(path, "rb") as f:
        data = base64.b64encode(f.read()).decode("ascii")
    mime, _ = mimetypes.guess_type(path)
    return f"data:{mime or 'image/jpeg'};base64,{data}"


def build_html(title: str, frames: list[dict]) -> str:
    """生成左图右文的 HTML 说明书"""
    rows = []
    for index, frame in enumerate(frames, start=1):
        image_src = _image_src(frame["image_path"])
        note = html.escape(str(frame.get("note", ""))).replace("\n", "<br>")
        rows.append(f"""
        <tr data-time="{float(frame['time'])}">
          <td class="shot-cell">
            <figure>
              <img src="{image_src}" alt="关键帧 {index} 截图">
              <figcaption>关键帧 {index} · {html.escape(format_time(frame["time"]))}</figcaption>
            </figure>
          </td>
          <td class="note-cell">{note or '<span class="empty">暂无备注</span>'}</td>
        </tr>""")

    manifest = {
        "version": 1,
        "title": title,
        "frames": [
            {"time": float(frame["time"]), "note": str(frame.get("note", ""))}
            for frame in frames
        ],
    }
    manifest_json = json.dumps(manifest, ensure_ascii=False).replace("<", "\\u003c")

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} · 图文说明书</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 32px;
    background: var(--bg);
    color: var(--fg);
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    --shot-width: 70%;
    --cols: 3;
    --bg: #f4f4f5;
    --fg: #18181b;
    --muted: #71717a;
    --panel: #fff;
    --border: #e4e4e7;
    --head: #fafafa;
    --btn-bg: #fff;
    --btn-fg: #3f3f46;
    --btn-border: #d4d4d8;
    --active-bg: #18181b;
    --active-fg: #fff;
    --empty: #a1a1aa;
  }}
  body[data-theme="dark"] {{
    --bg: #18181b;
    --fg: #f4f4f5;
    --muted: #a1a1aa;
    --panel: #27272a;
    --border: #3f3f46;
    --head: #1f1f23;
    --btn-bg: #27272a;
    --btn-fg: #f4f4f5;
    --btn-border: #3f3f46;
    --active-bg: #f4f4f5;
    --active-fg: #18181b;
    --empty: #71717a;
  }}
  body[data-shot-size="large"] {{ --shot-width: 100%; }}
  body[data-shot-size="small"] {{ --shot-width: 45%; }}
  body[data-grid-cols="2"] {{ --cols: 2; }}
  body[data-grid-cols="4"] {{ --cols: 4; }}
  body[data-grid-cols="5"] {{ --cols: 5; }}
  main {{ max-width: 1200px; margin: 0 auto; }}
  body[data-view="images"] main {{ max-width: 1600px; }}
  h1 {{ margin: 0 0 8px; font-size: 26px; }}
  .meta {{ margin: 0 0 16px; color: var(--muted); font-size: 13px; }}
  .size-bar {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
    margin: 0 0 20px;
  }}
  .size-bar .group {{ display: flex; align-items: center; gap: 10px; }}
  .size-bar span {{ color: var(--muted); font-size: 13px; }}
  .cols-group {{ display: none; }}
  body[data-view="images"] .cols-group {{ display: flex; }}
  body[data-view="images"] .size-group {{ display: none; }}
  .size-switch, .cols-switch {{ display: inline-flex; border: 1px solid var(--btn-border); border-radius: 8px; overflow: hidden; background: var(--btn-bg); }}
  .size-switch button, .cols-switch button {{
    border: none;
    background: transparent;
    padding: 6px 16px;
    font: inherit;
    font-size: 13px;
    color: var(--btn-fg);
    cursor: pointer;
  }}
  .cols-switch button {{ padding: 6px 14px; }}
  .size-switch button + button, .cols-switch button + button {{ border-left: 1px solid var(--btn-border); }}
  .size-switch button.active, .cols-switch button.active {{ background: var(--active-bg); color: var(--active-fg); }}
  .search-input {{
    width: 200px;
    margin-left: auto;
    border: 1px solid var(--btn-border);
    border-radius: 8px;
    background: var(--btn-bg);
    color: var(--fg);
    padding: 6px 10px;
    font: inherit;
    font-size: 13px;
    outline: none;
  }}
  .search-input::placeholder {{ color: var(--muted); }}
  .view-toggle, .theme-toggle {{
    border: 1px solid var(--btn-border);
    border-radius: 8px;
    background: var(--btn-bg);
    color: var(--btn-fg);
    padding: 6px 14px;
    font: inherit;
    font-size: 13px;
    cursor: pointer;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 10px;
    overflow: hidden;
  }}
  th, td {{
    padding: 16px;
    border-bottom: 1px solid var(--border);
    vertical-align: top;
    text-align: left;
  }}
  tr:last-child td {{ border-bottom: none; }}
  th {{ background: var(--head); font-weight: 600; }}
  .shot-cell {{ width: 58%; }}
  .note-cell {{ width: 42%; line-height: 1.8; white-space: normal; }}
  figure {{ margin: 0; }}
  img {{ width: var(--shot-width); max-width: 100%; border-radius: 8px; display: block; background: #09090b; }}
  figcaption {{ margin-top: 8px; color: var(--muted); font-size: 13px; }}
  .empty {{ color: var(--empty); }}
  .empty-result {{ margin: 20px 0; color: var(--muted); font-size: 14px; text-align: center; }}
  body[data-view="images"] table {{
    display: block;
    background: transparent;
    border: none;
    border-radius: 0;
    overflow: visible;
  }}
  body[data-view="images"] colgroup,
  body[data-view="images"] thead {{ display: none; }}
  body[data-view="images"] tbody {{
    display: grid;
    grid-template-columns: repeat(var(--cols), minmax(0, 1fr));
    gap: 12px;
  }}
  body[data-view="images"] tr {{ display: block; }}
  body[data-view="images"] td {{
    display: block;
    width: auto;
    padding: 0;
    border: none;
  }}
  body[data-view="images"] td.note-cell {{ display: none; }}
  body[data-view="images"] figcaption {{ display: none; }}
  body[data-view="images"] img {{ width: 100%; }}
  @media print {{
    body {{ background: #fff; padding: 0; }}
    .size-bar {{ display: none; }}
    table {{ border: none; }}
  }}
</style>
</head>
<body>
<main>
  <h1>{html.escape(title)}</h1>
  <p class="meta">共 {len(frames)} 个关键帧 · 导出于 {datetime.now().strftime('%Y-%m-%d %H:%M')}</p>
  <div class="size-bar">
    <div class="group size-group">
      <span>截图大小</span>
      <div class="size-switch" role="group" aria-label="截图大小">
        <button type="button" data-size="large">大</button>
        <button type="button" data-size="medium" class="active">中</button>
        <button type="button" data-size="small">小</button>
      </div>
    </div>
    <div class="group cols-group">
      <span>每行列数</span>
      <div class="cols-switch" role="group" aria-label="每行列数">
        <button type="button" data-cols="2">2 列</button>
        <button type="button" data-cols="3" class="active">3 列</button>
        <button type="button" data-cols="4">4 列</button>
        <button type="button" data-cols="5">5 列</button>
      </div>
    </div>
    <input type="search" class="search-input" id="searchInput" placeholder="搜索备注关键词" aria-label="搜索备注关键词">
    <button type="button" class="view-toggle" id="viewToggle">仅看图片</button>
    <button type="button" class="theme-toggle" id="themeToggle">夜间模式</button>
  </div>
  <table>
    <colgroup><col style="width:58%"><col style="width:42%"></colgroup>
    <thead>
      <tr><th>关键帧截图</th><th>备注说明</th></tr>
    </thead>
    <tbody>{''.join(rows)}
    </tbody>
  </table>
  <p class="empty-result" id="emptyResult" hidden>没有匹配的备注</p>
  <script id="graphic-manifest" type="application/json">{manifest_json}</script>
  <script>
    (function () {{
      var sizeButtons = document.querySelectorAll(".size-switch button");
      var sizes = ["large", "medium", "small"];
      function applySize(size) {{
        if (sizes.indexOf(size) === -1) size = "medium";
        document.body.setAttribute("data-shot-size", size);
        sizeButtons.forEach(function (btn) {{
          btn.classList.toggle("active", btn.getAttribute("data-size") === size);
        }});
        try {{ localStorage.setItem("graphic-shot-size", size); }} catch (e) {{}}
      }}
      sizeButtons.forEach(function (btn) {{
        btn.addEventListener("click", function () {{
          applySize(btn.getAttribute("data-size"));
        }});
      }});
      var savedSize = "medium";
      try {{ savedSize = localStorage.getItem("graphic-shot-size") || "medium"; }} catch (e) {{}}
      applySize(savedSize);

      var colsButtons = document.querySelectorAll(".cols-switch button");
      function applyCols(cols) {{
        if (["2", "3", "4", "5"].indexOf(cols) === -1) cols = "3";
        document.body.setAttribute("data-grid-cols", cols);
        colsButtons.forEach(function (btn) {{
          btn.classList.toggle("active", btn.getAttribute("data-cols") === cols);
        }});
        try {{ localStorage.setItem("graphic-grid-cols", cols); }} catch (e) {{}}
      }}
      colsButtons.forEach(function (btn) {{
        btn.addEventListener("click", function () {{
          applyCols(btn.getAttribute("data-cols"));
        }});
      }});
      var savedCols = "3";
      try {{ savedCols = localStorage.getItem("graphic-grid-cols") || "3"; }} catch (e) {{}}
      applyCols(savedCols);

      var viewToggle = document.getElementById("viewToggle");
      function applyView(view) {{
        if (view !== "images") view = "guide";
        document.body.setAttribute("data-view", view);
        viewToggle.textContent = view === "images" ? "图文教程" : "仅看图片";
        try {{ localStorage.setItem("graphic-view", view); }} catch (e) {{}}
      }}
      viewToggle.addEventListener("click", function () {{
        applyView(document.body.getAttribute("data-view") === "images" ? "guide" : "images");
      }});
      var savedView = "guide";
      try {{ savedView = localStorage.getItem("graphic-view") || "guide"; }} catch (e) {{}}
      applyView(savedView);

      var themeToggle = document.getElementById("themeToggle");
      function applyTheme(theme) {{
        if (theme !== "dark") theme = "light";
        document.body.setAttribute("data-theme", theme);
        themeToggle.textContent = theme === "dark" ? "日间模式" : "夜间模式";
        try {{ localStorage.setItem("graphic-theme", theme); }} catch (e) {{}}
      }}
      themeToggle.addEventListener("click", function () {{
        applyTheme(document.body.getAttribute("data-theme") === "dark" ? "light" : "dark");
      }});
      var savedTheme = "light";
      try {{ savedTheme = localStorage.getItem("graphic-theme") || "light"; }} catch (e) {{}}
      applyTheme(savedTheme);

      var searchInput = document.getElementById("searchInput");
      var emptyResult = document.getElementById("emptyResult");
      var rows = document.querySelectorAll("tbody tr");
      function applySearch() {{
        var keyword = searchInput.value.trim().toLowerCase();
        var matched = 0;
        rows.forEach(function (row) {{
          var noteCell = row.querySelector(".note-cell");
          var note = noteCell ? noteCell.textContent.toLowerCase() : "";
          var visible = !keyword || note.indexOf(keyword) !== -1;
          row.style.display = visible ? "" : "none";
          if (visible) matched++;
        }});
        emptyResult.hidden = !(keyword && matched === 0);
      }}
      searchInput.addEventListener("input", applySearch);
      applySearch();
    }})();
  </script>
</main>
</body>
</html>"""

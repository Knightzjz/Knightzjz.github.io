# 节日主题（festival themes）

页面平时是**普通设计**（`default`）。节日装饰（圣诞彩带、邮票邮戳、雪花、拐杖糖、红白绿拐杖糖硬糖质感 + 奶油白细边 + 丝绒冬青红果花环头像框（呼应 Special Thanks 致谢卡）、斜戴圣诞帽、祝词、火漆印章、Helen 致谢卡与彩蛋等）保存成主题包 `themes/<name>.json`，切换只要一句话。

## GitHub 端一键切换（推荐，无需本地）

整套主题引擎和主题包都备份在这个 GitHub 仓库里，不依赖本地文件：

- `.github/workflows/switch-theme.yml` — GitHub 端一键切换工作流
- `scripts/theme.py` — 主题引擎
- `themes/christmas.json` — 圣诞主题补丁包
- `themes/active.txt` — 当前生效主题

用法：打开 [Actions → Switch Theme](https://github.com/Knightzjz/Knightzjz.github.io/actions/workflows/switch-theme.yml)，点 **Run workflow**，选 `christmas`（圣诞）或 `default`（普通），再点绿色按钮即可；工作流会自动在 GitHub 上改好页面、提交推送，约 1 分钟后线上生效。换电脑、清掉本地文件、手机浏览器都能操作。

## 本地一键切换

```bash
python3 scripts/theme.py use christmas        # 变成圣诞主题
python3 scripts/theme.py use default          # 恢复普通（原始）设计
python3 scripts/theme.py current              # 当前生效的主题
python3 scripts/theme.py list                 # 列出已保存主题
python3 scripts/theme.py status               # 检查当前主题补丁是否完整（有没有被手改漂移）
```

加 `--push` 会顺便提交并推送到 `origin main`，约 1 分钟后线上生效。例如明年圣诞：

```bash
python3 scripts/theme.py use christmas --push
```

## 以后做新节日主题（万圣节、春节……）

1. 先回到普通设计：`python3 scripts/theme.py use default`
2. 直接改四个页面（`index.html`、`blog/index.html`、`blog/unified-fid.html`、`blog/unified-fid-en.html`）的 HTML / CSS / JS，本地预览确认
3. 存成主题并上线：`python3 scripts/theme.py save halloween --label "万圣节" --push`
4. 之后 `use default` / `use christmas` / `use halloween` 随便来回切；想再微调就切到该主题改完再 `save` 同名覆盖
5. 若希望 GitHub 端也能一键切到新主题，把主题名加进 `.github/workflows/switch-theme.yml` 的 `options` 并推送即可

## 原理与注意

- 主题包存的是「普通版 → 主题版」的文本补丁（`before/old/after → before/new/after`，带上下文，逐块精确匹配）。`use` 会先撤销当前主题再套用目标主题，并在写盘前做一次往返校验，校验不过不会动文件。
- 主题只管上面四个页面。`slides/index.html` 与 `slides/unified-fid.html` 由 `scripts/build_slides_page.py` 从 `scripts/slides_index_template.html` / `scripts/slides_template.html` 生成，不带主题装饰；若某天主题要覆盖讲座页，改模板后重建即可。
- 主题生效期间**尽量不要手改主题区域**（彩带/雪花/花环/致谢卡等）。改了以后 `use default` 或切换会报「anchor 匹配数不对」——这时在主题状态下改好，跑一次 `save <当前主题>` 即可重新生成补丁。
- 非主题内容（新闻、论文、博文正文、计数器等）改动不会影响装饰补丁本身；但注意：在主题生效时改了共享内容后，**不要把这次改动一起 `save` 进主题**，否则切回 `default` 时内容会跟着回退。正确做法是把共享内容同步进普通基线（本次置顶 News 双行合并与其 CSS 就已放进普通基线，不再属于圣诞主题补丁）。
- GitHub Action 每次推送自动改写的 `dateModified` / `article:modified_time` 时间戳由 `theme.py` 自动忽略：既不进补丁，也不做锚点上下文，所以机器人提交不会让主题报 drifted。
- 已保存主题：
  - `default`：普通（原始蓝金设计），内置基线，不需要 json；`use default` 时由主题包反向还原，和最近一次保存时的原始页面逐字节一致（时间戳除外）。
  - `christmas`：最终版圣诞主题（2026-12-26 重存，44 块补丁，覆盖 4 个页面；含圣诞树自动亮灯、祝福英文小字、摇树音效、感谢 Helen 行同款铃声等最新装饰）。
  `themes/active.txt` 记录当前生效主题（现为 `christmas`）。
- 几处非装饰的通用修复（CSP 去掉无效的 `frame-ancestors`、窄屏「听本文」按钮触控高度、头像容器 `line-height:0` 让圆环成正圆）已写进普通基线、不再作为补丁，两套主题都生效。
- 2026-12-25 的 `report/` → `slides/` 重构（按钮 `Slides`、中文「讲座」、sitemap 与页面路由）同样只改了普通基线，不占圣诞补丁；切到 `default` 后按钮仍是 `Slides`、链接仍是 `/slides/`，不会回退成 `Report`。

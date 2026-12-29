"""Inline, non-blocking comparison anchored to the current profile snapshot."""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from app.comparison import ComparisonRequest
from app.services import ServiceError
from desktop import theme
from desktop.i18n import t as tr
from desktop.tooltip import hide_tip, show_tip
from desktop.profile import AXIS_LABELS, action, colors, tabs
from desktop.widgets import MenuPicker, fmt_pp, label

MESSAGES = {
    "credentials": "在线对比需要先绑定 osu! API。",
    "engine": "未找到 pp 引擎，请检查安装文件。",
    "missing_components": "没有可比较的技能分量，请检查谱面和 pp 引擎。",
    "changed": "分析已更新，请刷新当前玩家后再比较。",
    "invalid": "请输入用户名、数字 ID 或 osu! 主页链接。",
    "not_found": "未找到该玩家，或对方的成绩不可见。",
    "network": "无法读取在线成绩，请检查网络后再试。",
    "self": "这是当前玩家，请选择其他人。",
    "demo_only": "演示模式下请选择示例玩家。分析真实玩家后可以查询其他账号。",
    "failed": "对比未完成，请重试。",
    "no_rank": "暂无全球排名，可以切换到指定玩家。",
    "cancelled": "已停止对比。",
}


def _relation_color(value: float, reference: float) -> str:
    """Greater = red, lower = green, equal = yellow (comparison convention)."""
    if value > reference + 0.005:
        return theme.RED
    if value < reference - 0.005:
        return theme.GREEN
    return theme.YELLOW


def plain(text="", role="muted", wrap=True):
    result = label("", role=role, wrap=wrap)
    result.setTextFormat(Qt.TextFormat.PlainText)
    result.setText(text)
    return result


class PairBars(QWidget):
    def __init__(self, row, scale):
        super().__init__()
        self.data = row
        self.scale = scale
        self.setMinimumHeight(32)
        self.setMinimumWidth(65)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        y = self.height() / 2 - 10
        for field, shade in (("base", colors()[self.data["axis"]]), ("reference", theme.MUTED)):
            p.setBrush(QColor(theme.FLOOR))
            p.drawRoundedRect(QRectF(0, y, self.width(), 7), 3, 3)
            width = self.width() * self.data[field] / self.scale
            p.setBrush(QColor(shade))
            p.drawRoundedRect(QRectF(0, y, width, 7), 3, 3)
            y += 12
        p.end()


class Distribution(QWidget):
    """A histogram, middle 50% interval, median and own score on the same scale."""

    def __init__(self, row, unit):
        super().__init__()
        self.row = row
        bins = row["histogram"]
        self.low, self.high, self.step = bins["start"], bins["end"], bins["step"]
        self.counts = bins["counts"]
        self.hover = -1
        self.unit = unit
        self.setMouseTracking(True)
        self.setMinimumWidth(78)
        self.setFixedHeight(37)
        self.setAccessibleName(tr(AXIS_LABELS[row["axis"]]))
        suffix = "%" if unit == "shares" else " pp"
        points = (row["values"][0], row["q1"], row["reference"], row["q3"], row["values"][-1])
        text = (
            tr("从最低到最高，按四分位数排列")
            + "\n"
            + "   ·   ".join(f"{v:,.2f}" for v in points)
            + suffix
        )
        text += "\n" + tr("本人") + f"   {row['base']:,.2f}{suffix}"
        self.setAccessibleDescription(text)

    def mouseMoveEvent(self, event):
        fraction = (event.position().x() - 7) / max(1, self.width() - 14)
        i = max(0, min(len(self.counts) - 1, int(fraction * (self.high - self.low) / self.step)))
        if self.hover != i:
            self.hover = i
            a = self.low + i * self.step
            b = min(a + self.step, self.high)
            suffix = "%" if self.unit == "shares" else " pp"
            count = tr("{n} 人", n=self.counts[i])
            sign = "≤" if i == len(self.counts) - 1 else "<"
            text = f"{a:,.2f} ≤ {tr(AXIS_LABELS[self.row['axis']])} {sign} {b:,.2f}{suffix}  ·  {count}"
            show_tip(text, owner=self)
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.hover = -1
        hide_tip()
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        left, width, y = 7, self.width() - 14, self.height() - 8
        span = self.high - self.low

        def x(value):
            return left + (value - self.low) * width / span

        color = QColor(colors()[self.row["axis"]])
        counts = self.counts
        step = self.step * width / span
        peak = max(counts)
        painter.setPen(Qt.PenStyle.NoPen)
        shade = QColor(color)
        shade.setAlpha(125)
        painter.setBrush(shade)
        for i, n in enumerate(counts):
            if n:
                h = 2 + (y - 7) * n / peak
                painter.setBrush(color if i == self.hover else shade)
                bar_width = max(1.0, min(step, width - i * step) - 1.4)
                painter.drawRoundedRect(
                    QRectF(left + i * step + 0.7, y - h - 3, bar_width, h), 1.5, 1.5
                )
        painter.setPen(QPen(QColor(theme.LINE), 2))
        painter.drawLine(left, y, left + width, y)
        a, b = x(self.row["q1"]), x(self.row["q3"])
        painter.setPen(QPen(color, 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(a, y), QPointF(b, y))
        median = x(self.row["reference"])
        painter.setPen(QPen(QColor(theme.TEXT), 2))
        painter.drawLine(QPointF(median, y - 19), QPointF(median, y + 4))
        painter.setBrush(color)
        painter.setPen(QPen(QColor(theme.PANEL), 2))
        painter.drawEllipse(QPointF(x(self.row["base"]), y), 6, 6)
        painter.end()


def cancel_comparison(api, prefs):
    """A comparison job can outlive its panel while the dashboard is hidden."""
    key = prefs.pop("job", "")
    if key:
        api.comparisons.cancel(key)


class ComparisonPanel(QFrame):
    def __init__(self, api, payload, source, prefs, setup):
        super().__init__()
        self.setObjectName("card")
        self.api = api
        self.prefs = prefs
        self.preview_index = -1
        self.setup = setup
        meta, user = payload.get("meta") or {}, payload.get("user") or {}
        self.context = {
            "source": source,
            "player": str((meta.get("player") or {}).get("id", user.get("id", ""))),
            "mode": "all" if meta.get("mode") == "all" else "official",
            "stamp": meta.get("generated_at") or "",
        }
        self.timer = QTimer(self)
        self.timer.setInterval(120)
        self.timer.timeout.connect(self.poll)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 13, 20, 15)
        layout.setSpacing(9)
        head = QHBoxLayout()
        self.heading = label("技能对比", role="cardTitle")
        self.subtitle = plain()
        self.modes, self.buttons = tabs(
            [("peers", "同水平"), ("player", "指定玩家")], self.kind, self.select
        )
        head.addWidget(self.heading)
        head.addSpacing(6)
        head.addWidget(self.modes)
        head.addSpacing(6)
        head.addWidget(self.subtitle, 1)
        self.switch, self.units = tabs(
            [("pp", "加权 pp"), ("shares", "占比")], prefs.get("unit", "pp"), self.set_unit
        )
        head.addWidget(self.switch)
        self.hide_button = action("收起", self.toggle_body)
        head.addWidget(self.hide_button)
        layout.addLayout(head)

        self.body = QWidget()
        layout.addWidget(self.body)
        layout = QVBoxLayout(self.body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.form = QWidget()
        row = QHBoxLayout(self.form)
        row.setContentsMargins(0, 0, 0, 0)
        self.target = QLineEdit()
        self.target.setPlaceholderText(tr("用户名、玩家 ID 或 osu! 主页链接"))
        self.target.setAccessibleName(tr("指定玩家"))
        self.target.setMaxLength(300)
        self.target.setClearButtonEnabled(True)
        self.target.setText(prefs.get("target", ""))
        self.target.returnPressed.connect(self.lookup)
        self.target.textEdited.connect(self.edited)
        self.choices = MenuPicker()
        self.choices.setAccessibleName(tr("已分析的玩家"))
        self.choices.setMinimumWidth(190)
        self.choices.setMaximumWidth(280)
        self.choices.setStyleSheet("QComboBox::drop-down {width: 22px;}")
        self.choices.activated.connect(self.choose)
        self.submit = action("比较", self.lookup, "primary")
        row.addWidget(self.choices)
        row.addWidget(self.target, 1)
        row.addWidget(self.submit)
        if source == "demo":
            row.addStretch(1)
        layout.addWidget(self.form)
        status = QHBoxLayout()
        self.message = plain()
        self.cancel = action("停止计算", self.stop_and_reload)
        status.addWidget(self.message, 1)
        status.addWidget(self.cancel)
        layout.addLayout(status)
        self.figure = QGridLayout()
        self.figure.setHorizontalSpacing(14)
        self.figure.setVerticalSpacing(7)
        layout.addLayout(self.figure)
        self.bottom = QHBoxLayout()
        self.note = plain()
        self.bottom.addWidget(self.note, 1)
        self.members = action("样本详情", self.toggle_members)
        self.members.setCheckable(True)
        self.bottom.addWidget(self.members)
        self.more = action("联网补充样本", self.fetch, "primarySmall")
        self.settings = action("绑定 API", self.bind, "primarySmall")
        self.bottom.addWidget(self.more)
        self.bottom.addWidget(self.settings)
        layout.addLayout(self.bottom)
        self.listing = QTextBrowser()
        self.listing.setOpenLinks(False)
        self.listing.anchorClicked.connect(self.inspect_member)
        self.listing.setAccessibleName(tr("样本详情"))
        self.listing.setStyleSheet(
            f"QTextBrowser {{color:{theme.MUTED};background:{theme.FLOOR};"
            "border:none;padding:6px;border-radius:8px;font-size:13px;}"
        )
        layout.addWidget(self.listing)
        self.choices.hide()
        if not payload.get("skills3") or not hasattr(api, "comparisons"):
            self.hide()
        else:
            self.restore()

    @property
    def kind(self):
        return self.prefs.get("kind", "peers")

    def toggle_body(self):
        self.prefs["collapsed"] = not self.prefs.get("collapsed", False)
        self.sync_body()

    def sync_body(self):
        collapsed = self.prefs.get("collapsed", False)
        self.body.setVisible(not collapsed)
        self.hide_button.setText(tr("展开" if collapsed else "收起"))
        self.switch.setVisible(
            not collapsed and bool((self.prefs.get("result") or {}).get("members"))
        )

    def restore(self):
        named = self.kind == "player"
        self.buttons[self.kind].setChecked(True)
        self.form.setVisible(named)
        self.target.setVisible(self.context["source"] != "demo")
        self.submit.setVisible(self.context["source"] != "demo")
        if self.prefs.get("job"):
            self.busy()
            self.timer.start()
        elif self.prefs.get("result"):
            self.render(self.prefs["result"])
        else:
            self.start()
        self.sync_body()

    def pause_polling(self):
        self.timer.stop()

    def stop(self):
        self.pause_polling()
        cancel_comparison(self.api, self.prefs)

    def stop_and_reload(self):
        self.stop()
        result = self.prefs.get("result") or {}
        if result.get("preview_size"):
            self.render({**result, "paused": True})
        else:
            self.start()

    def select(self, kind):
        self.prefs["collapsed"] = False
        if self.kind == kind:
            self.sync_body()
            return
        self.stop()
        self.prefs["kind"] = kind
        self.prefs.pop("result", None)
        self.restore()
        if kind == "player" and self.context["source"] != "demo":
            self.target.setFocus()

    def edited(self, text):
        self.prefs["target"] = text
        self.prefs.pop("selected_id", None)
        self.stop()
        self.render({"reason": "select", "choices": self.prefs.get("choices", [])})

    def choose(self, index):
        name = self.choices.itemData(index) or ""
        self.target.setText(name)
        choice = next((p for p in self.prefs.get("choices", []) if p["name"] == name), {})
        self.prefs["selected_id"] = choice.get("id", "")
        self.lookup()

    def inspect_member(self, url):
        if self.kind != "peers":
            return
        uid = url.toString().removeprefix("peer:")
        for person in self.prefs["result"]["members"]:
            if uid == person["id"]:
                self.prefs["selected_id"] = uid
                self.prefs["target"] = person["name"]
                self.target.setText(person["name"])
                self.select("player")
                return

    def lookup(self):
        self.prefs["target"] = self.target.text().strip()
        self.start()

    def bind(self):
        self.setup()
        if self.api.api_configured:
            self.fetch()

    def fetch(self):
        self.start(online=True)

    def start(self, *, online=False):
        self.stop()
        self.prefs.pop("result", None)
        self.prefs["online"] = online
        self.busy()
        try:
            target = self.prefs.get("selected_id") or self.prefs.get("target", "")
            req = ComparisonRequest(
                **self.context,
                kind=self.kind,
                target=target if self.kind == "player" else "",
                online=online,
            )
            self.prefs["job"] = self.api.comparisons.start(req)["id"]
        except (ValueError, ServiceError, RuntimeError, OSError):
            self.render({"reason": "failed"})
            return
        self.timer.setInterval(420 if online else 80)
        self.timer.start()
        self.poll()

    def busy(self):
        self.preview_index = -1
        self.clear_chart()
        self.subtitle.clear()
        self.message.setText(tr("正在读取对比数据…"))
        self.message.show()
        self.submit.setEnabled(False)
        self.cancel.setVisible(self.prefs.get("online", False))
        self.choices.setEnabled(False)
        for item in (self.more, self.settings, self.switch, self.members, self.listing, self.note):
            item.hide()

    def poll(self):
        key = self.prefs.get("job")
        if not key:
            self.timer.stop()
            return
        task = self.api.comparisons.read(key)
        if task["status"] == "running":
            if task.get("stage") in {"calculate", "quick"}:
                preview = task.get("preview") or {}
                status = []
                if preview.get("discovered"):
                    status.append(tr("找到 {n} 位候选", n=preview["discovered"]))
                status.append(tr(
                    "正在生成前 20 张速览 · {i}/{n} 人" if task["stage"] == "quick"
                    else "正在计算技能分量  {i} / {n}", i=task["index"], n=task["count"]
                ))
                if preview.get("maps"):
                    done, total = preview["maps"]
                    status.append(tr("谱面 {done}/{total}", done=done, total=total))
                self.message.setText("  ·  ".join(status))
                version = (preview.get("count"), preview.get("preview_size"))
                if "window" in preview and version != self.preview_index:
                    self.preview_index = version
                    self.set_range(preview)
                    if preview.get("members"):
                        self.prefs["result"] = preview
                        self.note.show()
                        self.show_chart(preview)
                        self.sync_body()
            elif task.get("stage") == "ranking":
                self.message.setText(tr("正在查找全球排名相邻的玩家…"))
            elif task.get("stage") == "profile":
                self.message.setText(tr("正在读取玩家资料…"))
            return
        self.stop()
        self.render(task.get("result") or {"reason": "cancelled"})

    def set_unit(self, unit):
        self.prefs["unit"] = unit
        if (self.prefs.get("result") or {}).get("members"):
            self.show_chart(self.prefs["result"])
            if self.members.isChecked():
                self.refresh_listing()

    def clear_chart(self):
        while self.figure.count():
            item = self.figure.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()

    def show_chart(self, data):
        self.clear_chart()
        unit = self.prefs.get("unit", "pp")
        ratio = unit == "shares"
        group = self.kind == "peers"
        rows = data[unit]
        if group:
            names = [
                "",
                tr("排名邻近玩家的分布"),
                tr("本人"),
                tr("中位数"),
                tr("中间 50%"),
                tr("高于人数"),
            ]
            widths = [0, 0, 106, 100, 138, 83]
        else:
            names = [
                "",
                tr("当前玩家 / 参考"),
                data["base"]["name"],
                data["members"][0]["name"],
                tr("差值（百分点）") if ratio else tr("分量差"),
            ]
            widths = [0, 0, 136, 136, 136]
            scale = max(1, *(max(r["base"], r["reference"]) for r in rows))
        for col, text in enumerate(names):
            caption = plain(text, wrap=False)
            caption.setToolTip(text)
            if col > 1:
                caption.setFixedWidth(widths[col])
                caption.setText(
                    caption.fontMetrics().elidedText(
                        text, Qt.TextElideMode.ElideRight, widths[col] - 1
                    )
                )
                caption.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.figure.addWidget(caption, 0, col)
        self.figure.setColumnMinimumWidth(0, 58)
        self.figure.setColumnStretch(1, 1)
        suffix = "%" if ratio else " pp"
        for i, row in enumerate(rows, 1):
            name = label(AXIS_LABELS[row["axis"]], role="skillAxis")
            name.setStyleSheet(f"color:{colors()[row['axis']]}")
            self.figure.addWidget(name, i, 0)
            texts = [f"{row[k]:,.2f}{suffix}" for k in ("base", "reference")]
            if group:
                chart = Distribution(row, unit)
                interval = (
                    f"{row['q1']:.2f}–{row['q3']:.2f}%"
                    if ratio
                    else f"{row['q1']:,.0f}–{row['q3']:,.0f} pp"
                )
                texts.extend([interval, f"{row['below']} / {data['count']}"])
            else:
                chart = PairBars(row, scale)
                sign = "+" if row["delta"] > 0 else ""
                texts.append(f"{sign}{row['delta']:,.2f}" + ("" if ratio else " pp"))
            self.figure.addWidget(chart, i, 1)
            for j, text in enumerate(texts, 2):
                value = plain(
                    text, "numeric" if j == 2 or (not group and j == 4) else "legend", wrap=False
                )
                color = None
                if group and j == 2:
                    color = _relation_color(row["base"], row["reference"])
                elif not group:
                    if j == 2:
                        color = _relation_color(row["base"], row["reference"])
                    elif j == 3:
                        color = _relation_color(row["reference"], row["base"])
                    elif j == 4:
                        color = _relation_color(row["delta"], 0.0)
                if color:
                    value.setStyleSheet(f"color:{color};")
                value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.figure.addWidget(value, i, j)
        if group:
            note = tr("当前按每人前 20 张谱面比较。") if data.get("preview_size") else ""
            note += tr("圆点是本人，竖线是中位数，色带表示中间 50% 的玩家。")
            if data["count"] < 10:
                note += tr("样本较少，仅供参考。")
            if ratio:
                note += tr("占比只反映技能构成。")
            if self.more.isVisibleTo(self.body):
                note += tr("联网会下载缺失谱面，可随时停止。")
        else:
            note = tr(
                "彩条为当前玩家，灰条为参考。差值为当前玩家减去参考，占比只反映个人构成。"
                if ratio
                else "按每图最佳成绩加权。分量 pp 受样本量影响，不含准确率与奖励。"
            )
        self.note.setText(note)

    def toggle_members(self, checked):
        if checked:
            self.refresh_listing()
        self.listing.setVisible(checked)
        self.members.setText(tr("隐藏详情" if checked else "样本详情"))

    def set_range(self, data):
        low, high = data["window"]
        if not data["count"]:
            self.subtitle.setText(tr("全球 #{rank}", rank=f'{data["rank"]:,}'))
            return
        prefixes = []
        if data.get("demo"):
            prefixes.append(tr("合成示例"))
        if data.get("preview_size"):
            prefixes.append(tr("前 20 张速览"))
        if data.get("expanded"):
            prefixes.append(tr("相近排名"))
        text = tr(
            "全球 #{low}–#{high} · {n}/{total} 人",
            low=f"{low:,}",
            high=f"{high:,}",
            n=data["count"],
            total=data["capacity"],
        )
        regions = data.get("sample_regions", [])
        if data.get("expanded") and len(regions) == 1:
            text += " · " + regions[0]
        self.subtitle.setText(" · ".join([*prefixes, text]))

    def render(self, data):
        self.prefs["result"] = data
        self.clear_chart()
        named = self.kind == "player"
        demo = self.context["source"] == "demo"
        self.submit.setEnabled(bool(self.target.text().strip()))
        self.choices.setEnabled(True)
        if named:
            if "choices" in data:
                self.prefs["choices"] = data["choices"]
            self.choices.clear()
            self.choices.addItem(tr("选择示例玩家" if demo else "已分析的玩家"), None)
            for option in self.prefs.get("choices", []):
                self.choices.addItem(
                    f"{option['name']}   ·   {fmt_pp(option['total'])} pp", option["name"]
                )
            self.choices.setVisible(demo or self.choices.count() > 1)
            self.choices.setCurrentIndex(
                max(0, self.choices.findData(self.prefs.get("target", "")))
            )
        issue = data.get("reason")
        self.cancel.hide()
        self.settings.setVisible(issue == "credentials")
        self.members.setVisible(bool(data.get("members")))
        self.members.setChecked(False)
        self.toggle_members(False)
        self.message.setVisible(bool(issue or data.get("warning")))
        if data.get("warning"):
            self.message.setText(tr(MESSAGES[data["warning"]]))
        self.more.setText(tr("联网查询" if named else "联网补充样本"))
        self.more.setVisible(
            bool(data.get("online"))
            and issue
            in {
                "uncached",
                "insufficient",
                "network",
                "not_found",
                "no_rank",
                None,
            }
        )
        self.subtitle.setText(tr("合成示例") if demo else "")
        self.note.clear()
        self.note.show()
        self.sync_body()
        if data.get("window"):
            self.set_range(data)
        if issue:
            text = tr(MESSAGES.get(issue, "对比未完成，请重试。"))
            if issue == "insufficient":
                count = data["count"]
                notes = []
                if data.get("warning") == "network":
                    text = tr("候选玩家的成绩未能完整读取，请检查网络后重试。")
                elif data.get("searched"):
                    if data.get("discovered"):
                        text = tr("已查到 {n} 位候选，{valid} 位达到统计要求，至少需要 3 位。",
                                  n=data["discovered"], valid=count)
                        notes.append(tr("每人至少需要 20 条可计算成绩，分量覆盖率不低于 80%。"))
                    else:
                        text = tr("可查榜单内暂未找到相近名次。")
                    if data.get("regions"):
                        notes.append(tr("已查地区榜 {regions}", regions=" / ".join(data["regions"])))
                elif data.get("online"):
                    if not count:
                        text = tr("本机还没有同水平样本，尚未联网查找。")
                        self.more.setText(tr("联网查找同水平玩家"))
                    else:
                        text = tr("本机有 {n} 位可比玩家，至少需要 3 位才能显示分布。", n=count)
                    if data.get("flexible"):
                        notes.append(tr("优先取全球名次最接近的 100 人，名次差不超过 1%。"))
                    notes.append(tr("先用每人前 20 张谱面速览，再补全成绩。会下载缺失谱面，可随时停止。"))
                else:
                    text = tr("本机有 {n} 位可比玩家，至少需要 3 位才能显示分布。", n=count)
                    notes.append(tr("可以先分析排名相邻的玩家，或切换到指定玩家。"))
                self.note.setText(" ".join(notes))
            elif issue == "no_rank" and data.get("online"):
                text = tr("本地成绩没有全球排名，可用玩家 ID 联网匹配。")
                self.more.setText(tr("查询排名并比较"))
                self.note.setText(
                    tr(
                        "最多读取 100 人的公开成绩并下载缺失谱面。首次计算耗时较长，可随时停止并保留进度。"
                    )
                )
            elif issue == "uncached":
                text = (
                    tr("还没有这位玩家的分析。")
                    if data.get("online")
                    else tr("请选择同一计分范围内已分析的本地玩家。")
                )
            elif issue == "select":
                text = tr(
                    "选择一个示例玩家查看两人差异。"
                    if demo
                    else "可选择已有分析，也可输入其他玩家。"
                )
            self.message.setText(text)
            self.note.setVisible(bool(self.note.text()))
            return
        players = data["members"]
        if named:
            target = players[0]
            self.subtitle.setText(
                (tr("合成示例") + "  ·  " if demo else "")
                + f"{target['name']}  ·  {fmt_pp(target['total'])} pp"
            )
            self.more.setText(tr("更新对方成绩"))
            self.more.setVisible(target["source"] == "api" and bool(data.get("online")))
        else:
            self.more.setVisible(
                bool(data.get("online"))
                and (data["count"] < data["capacity"] or data.get("stale", False))
            )
            if data["count"] == data["capacity"]:
                self.more.setText(tr("更新样本"))
            self.more.setToolTip(
                tr(
                    "最多读取 100 人的公开成绩并下载缺失谱面。首次计算耗时较长，可随时停止并保留进度。"
                )
            )
        if data.get("paused"):
            self.message.setText(tr("已停止，保留当前速览。"))
            self.message.show()
            self.more.setText(tr("继续计算"))
            self.members.hide()
        self.show_chart(data)

    def refresh_listing(self):
        data = self.prefs["result"]
        group = self.kind == "peers"
        unit = self.prefs.get("unit", "pp")
        percent = unit == "shares"

        def number(value):
            return f"{value * 100:.2f}%" if percent else f"{value:,.2f}"

        headers = [
            tr("玩家"),
            *(tr(axis) for axis in AXIS_LABELS.values()),
            "pp",
            tr("成绩数"),
            tr("来源"),
        ]
        html = []
        if group:
            html.append(
                escape(
                    tr("按分析时的全球排名选取，排除本人。至少 20 条成绩，分量覆盖率不低于 80%。")
                )
            )
            if data.get("expanded"):
                html.append(" " + escape(tr(
                    "全球前后 50 名内有 {n} 人，其余样本的全球名次差不超过 1%。",
                    n=data["exact_count"],
                )))
            if data.get("sample_regions"):
                html.append(" " + escape(tr("样本地区 {regions}", regions=" / ".join(data["sample_regions"]))))
            html.append(" " + escape(tr("点玩家名可直接比较。")))
        html.append('<table width="100%" cellspacing="0" cellpadding="4">')
        html.append("<tr>" + "".join(f"<td><b>{escape(t)}</b></td>" for t in headers) + "</tr>")
        for i, person in enumerate([data["base"], *data["members"]]):
            name = escape(person["name"])
            if i and group:
                name = f'<a style="color:{theme.ACCENT}" href="peer:{person["id"]}">{name}</a>'
            if person.get("rank"):
                name = f"#{person['rank']:,}　{name}"
            origin = tr(
                {"local": "本地成绩", "api": "osu! API", "demo": "合成示例"}[person["source"]]
            )
            cells = [
                name,
                *(number(person[unit][k]) for k in AXIS_LABELS),
                fmt_pp(person["total"]),
                f"{person['sample']} / {person['available']}",
                escape(origin + "  " + person["date"][:10]),
            ]
            html.append("<tr>" + "".join(f"<td>{v}</td>" for v in cells) + "</tr>")
        self.listing.setHtml("".join(html) + "</table>")
        self.listing.setFixedHeight(232 if group else 110)

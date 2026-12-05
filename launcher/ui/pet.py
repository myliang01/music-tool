"""桌面宠物猫：由启动器直接绘制的独立悬浮窗。

拆解自技能「桌面宠物工坊」(desktop-pet-maker) 的互动设计：
  - 六种性格台词库（暖心/傲娇/毒舌/话痨/高冷/中二）
  - 状态机：待机呼吸 / 溜达 / 拖拽挣扎 / 抛投落地反弹 / 点击撒娇 / 闲置打盹
  - 气泡对话、右键菜单（说话/性格/大小/暂停/隐藏）

不依赖任何图片资源，全部用 QPainter 矢量绘制；Pet 随启动器退出而关闭。
"""
import math
import random
import time

from PyQt6.QtCore import Qt, QTimer, QPoint, QPointF, QRectF
from PyQt6.QtGui import (
    QAction, QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF,
)
from PyQt6.QtWidgets import QApplication, QLabel, QMenu, QWidget

# 六种性格台词库（含音乐/下载主题）—— 拆解自 desktop-pet-maker/scripts/personality.py
PERSONALITIES = {
    "暖心": {
        "desc": "温柔体贴，会提醒你喝水休息",
        "greet": ["在呢～", "摸摸头，辛苦啦", "今天也一起加油吧", "你来啦，我等你很久了", "抱抱～"],
        "idle": ["要不要喝口水？", "肩膀放松一下～", "我在呢，不用怕", "今天的你也很棒",
                 "歌单我帮你守着", "累了就靠一会儿吧", "下载好了记得听哦"],
        "drag": ["哎哎，轻点～", "被你拎起来啦！", "放我下来嘛～"],
        "sleep": ["Zzz…（梦到你了）", "呼…呼…", "Zzz…别走太远哦"],
        "fall": ["稳稳落地！", "安全着陆～", "哎呀，还好我有肉垫"],
    },
    "傲娇": {
        "desc": "嘴硬心软，明明关心你偏不承认",
        "greet": ["哼，你才来啊", "别得意，我只是刚好在这儿", "才、才没有在等你", "哦，你来了啊"],
        "idle": ["我才不关心你在干嘛", "别看我，看你的屏幕去", "哼，无聊",
                 "（偷偷瞄你一眼）", "你的歌单我才没听"],
        "drag": ["放我下来！", "喂！别摇我", "再晃我可要生气了哦"],
        "sleep": ["Zzz…别吵…", "（假装睡着）", "Zzz…才不是在等你"],
        "fall": ["哼，才没摔疼", "笨蛋，接住我啊"],
    },
    "毒舌": {
        "desc": "嘴上不饶人，其实句句在理",
        "greet": ["哟，还活着呢", "又来摸鱼了？", "你今天的效率…算了不说了"],
        "idle": ["坐姿注意点，颈椎要紧", "你盯屏幕的时间比我掉的毛还多",
                 "再不喝水你就要变标本了", "我不说第二遍", "这已经是今天第几次走神了"],
        "drag": ["手劲挺大啊", "放手，我这身毛很贵的", "再拎我我要咬人了"],
        "sleep": ["Zzz…（睡比陪你有意思）", "Zzz…别叫醒我"],
        "fall": ["啧，丢人", "算你运气好，我没摔坏"],
    },
    "话痨": {
        "desc": "话很多，一个人在那也能说半天",
        "greet": ["你来啦！我跟你说哦今天我……算了先不说了", "嗨嗨嗨！",
                  "终于有人陪我说话了！", "你知道吗你知道吗！"],
        "idle": ["你说云为什么会飘呢", "我刚刚数了一下，这是第 128 次眨眼",
                 "要不要听我讲个冷笑话", "今天第 3 次想跟你说话了",
                 "你下载的歌我都听过了", "我在想中午吃什么"],
        "drag": ["哇！起飞！", "再高一点再高一点！", "我是不是飞起来了！"],
        "sleep": ["Zzz…（梦里还在说话）", "Zzz…然后那只猫就……"],
        "fall": ["哎哟！我落地了！跟你说我刚才在空中看到……"],
    },
    "高冷": {
        "desc": "惜字如金，能一个字说完绝不多说",
        "greet": ["嗯。", "……", "你在。", "来了。"],
        "idle": ["…", "（安静地看着你）", "无事。", "。", "（转身）"],
        "drag": ["…放我下来。", "（面无表情）", "……"],
        "sleep": ["…Zzz", "（睡）"],
        "fall": ["…", "落。"],
    },
    "中二": {
        "desc": "热血夸张，把自己当守护使魔",
        "greet": ["吾乃守护此桌面的使魔！", "终于召唤我了吗，契约者",
                  "命运的齿轮开始转动了", "黑暗即将退散！"],
        "idle": ["黑暗之力正在聚集…大概是没关灯", "我在守护你的屏幕，放心",
                 "以吾之名，赐你今日好运！", "封印松动了…才怪", "感觉到一股神秘力量"],
        "drag": ["放开吾！吾乃自由之身！", "这股力量…不可小觑", "飞翔吧！在这无垠的桌面！"],
        "sleep": ["Zzz…（蓄力中）", "Zzz…封印恢复中…"],
        "fall": ["吾乃不死之身！", "区区重力，何足挂齿"],
    },
}
PERSONA_NAMES = list(PERSONALITIES.keys())

THEMES = {
    "奶糖": {"body": "#FFF6E8", "fur": "#F3C98F", "ear": "#F6B8C0", "eye": "#2B2B2B"},
    "芝麻": {"body": "#EEF1F6", "fur": "#8F9BAB", "ear": "#C9D3E0", "eye": "#2B2B2B"},
}

GRAVITY = 1.1
IDLE_SLEEP_MS = 45000
PET_W, PET_H = 132, 152


class PetBubble(QLabel):
    """跟随宠物显示的圆角气泡台词，定时自动消失。"""

    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setStyleSheet(
            "QLabel{background:rgba(255,253,231,0.97);color:#5D4037;"
            "border:2px solid #E0C9A0;border-radius:12px;"
            "padding:7px 11px;font-size:12px;font-family:'Microsoft YaHei';}")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.adjustSize()


class DesktopPet(QWidget):
    """可拖拽抛投、会溜达打盹、多性格的桌面宠物猫。"""

    def __init__(self, persona="暖心", theme="奶糖", parent=None):
        super().__init__(parent)
        self.persona = persona if persona in PERSONALITIES else "暖心"
        self.theme_name = theme if theme in THEMES else "奶糖"
        self.theme = THEMES[self.theme_name]

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(PET_W, PET_H)
        self.setToolTip("老陈音乐工具 · 桌面宠物（拖拽我、右键有惊喜）")

        screen = QApplication.primaryScreen().availableGeometry()
        self.screen_l, self.screen_t = screen.left(), screen.top()
        self.screen_r, self.screen_b = screen.right(), screen.bottom()
        self.floor_y = self.screen_b - 4

        # 初始落在屏幕右下角偏上
        self.px = self.screen_r - PET_W - 90
        self.py = self.screen_b - PET_H - 120
        self.move(self.px, self.py)

        # 状态机
        self.state = "idle"          # idle / walk / drag / fall / sleep / click
        self.mood = "normal"         # normal / happy / sleep / love
        self.frame = 0
        self.vx = 2.0
        self.vy = 0.0
        self.facing = 1              # 1 右 / -1 左
        self.last_interact = time.time() * 1000
        self._press_offset = None
        self._moved = False
        self._paused = False
        self._bubble = None
        self._bubble_timer = None

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(60)

    # ---------- 台词 ----------
    def _line(self, kind):
        pool = PERSONALITIES[self.persona].get(kind) or PERSONALITIES["暖心"][kind]
        return random.choice(pool)

    def say(self, text, hold=2600):
        if self._bubble:
            try:
                self._bubble.close()
            except Exception:
                pass
        bubble = PetBubble(text)
        self._bubble = bubble
        bubble.show()
        self._place_bubble()
        if self._bubble_timer:
            self._bubble_timer.stop()
        self._bubble_timer = QTimer(self)
        self._bubble_timer.setSingleShot(True)
        self._bubble_timer.timeout.connect(self._close_bubble)
        self._bubble_timer.start(hold)

    def _close_bubble(self):
        if self._bubble:
            try:
                self._bubble.close()
            except Exception:
                pass
        self._bubble = None

    def _place_bubble(self):
        if not self._bubble:
            return
        bx = self.px + (PET_W - self._bubble.width()) // 2
        bx = max(self.screen_l + 4, min(bx, self.screen_r - self._bubble.width() - 4))
        by = self.py - self._bubble.height() - 6
        by = max(self.screen_t + 4, by)
        self._bubble.move(bx, by)

    # ---------- 交互 ----------
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_offset = event.position().toPoint()
            self._moved = False
            self.last_interact = time.time() * 1000
            self.state = "drag"
            self.mood = "normal"
            self._close_bubble()

    def mouseMoveEvent(self, event):
        if self._press_offset is None:
            return
        pos = event.position().toPoint()
        dx = pos.x() - self._press_offset.x()
        dy = pos.y() - self._press_offset.y()
        if abs(dx) + abs(dy) > 4:
            self._moved = True
        self.px = max(self.screen_l, min(self.screen_r - PET_W, self.px + dx))
        self.py = max(self.screen_t, min(self.floor_y - PET_H, self.py + dy))
        self.move(self.px, self.py)
        self._place_bubble()

    def mouseReleaseEvent(self, event):
        if self._press_offset is None:
            return
        self._press_offset = None
        self.last_interact = time.time() * 1000
        if self._moved:
            # 抛投：进入自由落体并带着水平速度
            self.state = "fall"
            self.vy = 0.0
            self.mood = "normal"
        else:
            self.state = "click"
            self.frame = 0
            self.mood = random.choice(["happy", "love", "happy"])
            self.say(self._line("greet"))

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu{background:#FFFDF7;border:1px solid #E0C9A0;font-family:'Microsoft YaHei';}"
            "QMenu::item{padding:6px 18px;}"
            "QMenu::item:selected{background:#FDE8C4;}")
        menu.addAction("说句话", lambda: (self.say(self._line("idle")), self._poke()))
        persona_menu = menu.addMenu("性格（%s）" % self.persona)
        for name in PERSONA_NAMES:
            act = QAction("%s · %s" % (name, PERSONALITIES[name]["desc"]), persona_menu)
            act.setCheckable(True)
            act.setChecked(name == self.persona)
            act.triggered.connect(lambda checked=False, n=name: self.set_persona(n))
            persona_menu.addAction(act)
        theme_menu = menu.addMenu("换一只（%s）" % self.theme_name)
        for name in THEMES:
            act = QAction(name, theme_menu)
            act.setCheckable(True)
            act.setChecked(name == self.theme_name)
            act.triggered.connect(lambda checked=False, n=name: self.set_theme(n))
            theme_menu.addAction(act)
        menu.addSeparator()
        menu.addAction("变大一点", lambda: self._rescale(1.15))
        menu.addAction("变小一点", lambda: self._rescale(0.87))
        menu.addAction("恢复大小", lambda: self._rescale(None))
        menu.addSeparator()
        menu.addAction("暂停/继续", self.toggle_pause)
        menu.addAction("陪我一会儿（溜达）", self._start_walk)
        menu.addSeparator()
        menu.addAction("隐藏（右键托盘可再开）", self.hide)
        menu.exec(event.globalPos())

    def _poke(self):
        self.last_interact = time.time() * 1000
        self.state = "click"
        self.frame = 0
        self.mood = "happy"

    def set_persona(self, name):
        if name in PERSONALITIES:
            self.persona = name
            self._poke()
            self.say("好嘞，我现在是「%s」——%s" % (name, self._line("greet")), hold=3600)

    def set_theme(self, name):
        if name in THEMES:
            self.theme_name = name
            self.theme = THEMES[name]
            self.update()
            self.say("叮！我是%s，请多指教～" % name)

    def _rescale(self, factor):
        if factor is None:
            self._scale = 1.0
        else:
            self._scale = getattr(self, "_scale", 1.0) * factor
            self._scale = max(0.6, min(1.8, self._scale))
        w = max(60, int(PET_W * self._scale))
        h = max(70, int(PET_H * self._scale))
        self.setFixedSize(w, h)
        self.px = max(self.screen_l, min(self.screen_r - w, self.px))
        self.py = max(self.screen_t, min(self.floor_y - h, self.py))
        self.move(self.px, self.py)

    def toggle_pause(self):
        self._paused = not self._paused
        self.say("我先歇会儿～" if self._paused else "我回来啦！")

    def _start_walk(self):
        self.last_interact = time.time() * 1000
        self.state = "walk"
        self.frame = 0
        self.vx = random.choice([-1, 1]) * random.uniform(1.6, 3.2)
        self.facing = 1 if self.vx > 0 else -1

    # ---------- 状态机 ----------
    def _tick(self):
        if self._paused or not self.isVisible():
            return
        w, h = self.width(), self.height()
        idle_ms = time.time() * 1000 - self.last_interact

        if self.state == "fall":
            self.vy += GRAVITY
            self.py = min(self.floor_y - h, self.py + int(self.vy))
            if self.py >= self.floor_y - h:
                if abs(self.vy) > 3.5:
                    # 落地反弹，能量衰减
                    self.vy = -self.vy * 0.42
                    self.vx *= 0.7
                    self.px = max(self.screen_l, min(self.screen_r - w, self.px + int(self.vx)))
                    self.mood = "happy"
                else:
                    self.vy = 0.0
                    self.state = random.choice(["idle", "idle", "click"])
                    self.frame = 0
                    self.mood = "normal"
                    if random.random() < 0.6:
                        self.say(self._line("fall"), hold=2000)
            self.move(self.px, self.py)
        elif self.state == "walk":
            self.px += int(self.vx)
            if self.px <= self.screen_l:
                self.px = self.screen_l
                self.vx = abs(self.vx)
                self.facing = 1
            if self.px >= self.screen_r - w:
                self.px = self.screen_r - w
                self.vx = -abs(self.vx)
                self.facing = -1
            self.move(self.px, self.py)
            if random.random() < 0.008:
                self.state = random.choice(["idle", "idle", "click"])
                self.frame = 0
        elif self.state == "click":
            if self.frame >= 14:
                self.state = "idle"
                self.frame = 0
                self.mood = "normal"
        elif self.state in ("idle",) and random.random() < 0.004:
            self._start_walk()

        # 闲置过久 → 打盹；被打扰则醒来
        if idle_ms > IDLE_SLEEP_MS and self.state in ("idle", "click") and not self._paused:
            self.state = "sleep"
            self.frame = 0
            self.mood = "sleep"
            if random.random() < 0.35:
                self.say(self._line("sleep"), hold=3200)
        if self.state == "sleep":
            self.mood = "sleep"
            if random.random() < 0.002:
                self.say(self._line("sleep"), hold=2800)

        self.frame += 1
        self.update()

    # ---------- 绘制 ----------
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        t = self.frame

        # 呼吸/溜达的轻微起伏
        bob = 0
        if self.state in ("idle", "sleep"):
            bob = int(2 * math.sin(t * 0.09))
        elif self.state == "walk":
            bob = int(3 * abs(math.sin(t * 0.35)))
        # 绘制坐标以窗口水平中心为原点（头/耳/眼/胡须均按 ±x 对称设计），
        # y 保持顶部为 0（头 y=52、身体 y=h-46、阴影 y=h-10）。
        # 之前先 +w/2 再 -w/2 抵消，原点落在 x=0，导致左半边被裁出窗口。
        p.translate(w / 2, bob)
        if self.state == "fall":
            p.rotate(min(28, (t % 20) * 2) * (1 if self.facing > 0 else -1))
        p.scale(self.facing, 1)

        th = self.theme
        body_color = QColor(th["body"])
        fur_color = QColor(th["fur"])
        ear_color = QColor(th["ear"])
        eye_color = QColor(th["eye"])

        # 地面阴影
        shadow = QPainterPath()
        shadow.addEllipse(QPointF(0, h - 10), 34, 6)
        p.fillPath(shadow, QBrush(QColor(0, 0, 0, 28)))

        # 尾巴（摆动）
        tail_swing = 9 * math.sin(t * 0.14)
        tail = QPainterPath()
        tail.moveTo(38, h - 44)
        tail.cubicTo(66, h - 52 + tail_swing, 72, h - 86 + tail_swing, 56, h - 96)
        tail.cubicTo(64, h - 78 + tail_swing, 58, h - 58 + tail_swing, 34, h - 56)
        tail.closeSubpath()
        p.fillPath(tail, QBrush(fur_color))

        # 身体（渐变感：底色 + 浅色肚皮）
        body = QPainterPath()
        body.addEllipse(QPointF(0, h - 46), 38, 40)
        p.fillPath(body, QBrush(fur_color))
        belly = QPainterPath()
        belly.addEllipse(QPointF(0, h - 38), 24, 27)
        p.fillPath(belly, QBrush(body_color))

        # 爪子（走路时交替抬起）
        paw_up = int(4 * abs(math.sin(t * 0.35))) if self.state == "walk" else 0
        for i, cx in enumerate((-20, 20)):
            py = h - 12 - (paw_up if (i == 0 and self.facing > 0) or
                           (i == 1 and self.facing < 0) else 0)
            paw = QPainterPath()
            paw.addEllipse(QPointF(cx, py), 12, 7)
            p.fillPath(paw, QBrush(body_color))

        # 耳朵
        ear_l = QPolygonF([QPointF(-36, 44), QPointF(-30, 12), QPointF(-8, 34)])
        ear_r = QPolygonF([QPointF(36, 44), QPointF(30, 12), QPointF(8, 34)])
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(fur_color))
        p.drawPolygon(ear_l)
        p.drawPolygon(ear_r)
        p.setBrush(QBrush(ear_color))
        inner_l = QPolygonF([QPointF(-32, 38), QPointF(-29, 20), QPointF(-15, 33)])
        inner_r = QPolygonF([QPointF(32, 38), QPointF(29, 20), QPointF(15, 33)])
        p.drawPolygon(inner_l)
        p.drawPolygon(inner_r)

        # 头
        head = QPainterPath()
        head.addEllipse(QPointF(0, 52), 43, 40)
        p.setBrush(QBrush(body_color))
        p.drawPath(head)

        # 眼睛
        eye_y = 50
        if self.mood == "sleep":
            p.setPen(QPen(eye_color, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(-22, eye_y, -10, eye_y + 1)
            p.drawLine(10, eye_y + 1, 22, eye_y)
        elif self.mood == "love":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor("#EC4899")))
            for cx in (-17, 17):
                heart = QPainterPath()
                heart.moveTo(cx, eye_y + 5)
                heart.cubicTo(cx - 9, eye_y - 3, cx - 5, eye_y - 11, cx, eye_y - 5)
                heart.cubicTo(cx + 5, eye_y - 11, cx + 9, eye_y - 3, cx, eye_y + 5)
                p.drawPath(heart)
        elif self.mood == "happy":
            p.setPen(QPen(eye_color, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(-22, eye_y + 3, -16, eye_y - 2)
            p.drawLine(-16, eye_y - 2, -10, eye_y + 3)
            p.drawLine(10, eye_y + 3, 16, eye_y - 2)
            p.drawLine(16, eye_y - 2, 22, eye_y + 3)
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(eye_color))
            p.drawEllipse(QPointF(-17, eye_y), 5, 6.5)
            p.drawEllipse(QPointF(17, eye_y), 5, 6.5)
            p.setBrush(QBrush(QColor("#FFFFFF")))
            p.drawEllipse(QPointF(-18.5, eye_y - 1.8), 1.7, 2.2)
            p.drawEllipse(QPointF(15.5, eye_y - 1.8), 1.7, 2.2)

        # 腮红
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor(246, 184, 192, 150)))
        p.drawEllipse(QPointF(-30, 62), 6, 4)
        p.drawEllipse(QPointF(30, 62), 6, 4)

        # 鼻子 + 嘴
        nose = QPolygonF([QPointF(-3, 60), QPointF(3, 60), QPointF(0, 64)])
        p.setBrush(QBrush(QColor("#C98B93")))
        p.drawPolygon(nose)
        p.setPen(QPen(eye_color, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(0, 64, 0, 67)
        p.drawArc(QRectF(-8, 64, 8, 7), 0, 180)
        p.drawArc(QRectF(0, 64, 8, 7), 0, 180)

        # 胡须
        p.setPen(QPen(QColor(155, 139, 122, 170), 1, Qt.PenStyle.SolidLine))
        p.drawLine(-12, 62, -38, 58)
        p.drawLine(-12, 66, -38, 68)
        p.drawLine(12, 62, 38, 58)
        p.drawLine(12, 66, 38, 68)

        # 睡觉时头顶 Zzz
        if self.mood == "sleep":
            p.setPen(QPen(QColor("#8B7CF6")))
            font = QFont("Segoe UI", 13, QFont.Weight.Bold)
            p.setFont(font)
            z = int(t * 0.06) % 3
            p.drawText(-8 + z * 6, 4 - z * 8, "z")

        # 拖拽时挣扎的汗滴
        if self.state == "drag":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor("#7DD3FC")))
            p.drawEllipse(QPointF(34, 30), 3, 5)

        p.end()

    def closeEvent(self, event):
        self._close_bubble()
        self.timer.stop()
        super().closeEvent(event)


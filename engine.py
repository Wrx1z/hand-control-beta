"""Camera- and OS-independent gesture state machine."""
from dataclasses import dataclass
from math import hypot

@dataclass
class Settings:
    pinch_on: float = 0.42
    pinch_off: float = 0.425
    stable_frames: int = 2
    click_max_seconds: float = 0.9
    margin: float = 0.15
    smoothing: float = 0.22
    deadzone: float = 0.006
    click_freeze_seconds: float = 0.25
    thumb_drag_seconds: float = 0.3
    scroll_step: float = 0.008

class Engine:
    def __init__(self, config=None):
        self.c = config or Settings()
        self.reset()

    def reset(self):
        self.left = False
        self.right = False
        self.double = False
        self.scroll_y = None
        self.scroll_frames = 0
        self.scroll_kind = None
        self.dragging = False
        self.drag_source = None
        self.started = None
        self.left_release_started = None
        self.counts = {'left': 0, 'right': 0, 'double': 0, 'drag': 0}
        self.filtered = None
        self.freeze_until = 0.0

    def lost(self):
        actions = [('up',)] if self.dragging else []
        self.reset()
        return actions

    def update(self, points, now):
        if len(points) != 21:
            return self.lost()
        dist = lambda a, b: hypot(points[a][0]-points[b][0], points[a][1]-points[b][1])
        palm = max(dist(0, 9), 1e-6)
        ratios = {'left': dist(4, 8)/palm, 'right': dist(4, 12)/palm, 'double': dist(4, 16)/palm, 'drag': dist(8, 20)/palm}
        actions = []
        # Upright hand: either pinky only, or index+middle, with no pinches.
        # Pinky+index touching is reserved for dragging, never for scrolling.
        no_pinch = min(ratios.values()) > self.c.pinch_off
        pinky_pose = (points[20][1] < points[18][1] and points[8][1] > points[6][1]
                      and points[12][1] > points[10][1] and points[16][1] > points[14][1])
        two_pose = (points[8][1] < points[6][1] and points[12][1] < points[10][1]
                    and points[16][1] > points[14][1] and points[20][1] > points[18][1])
        kind = ('pinky' if pinky_pose else 'two' if two_pose else None) if no_pinch and not self.dragging else None
        if kind != self.scroll_kind:
            self.scroll_kind = kind
            self.scroll_frames = 0
            self.scroll_y = None
        self.scroll_frames = self.scroll_frames + 1 if kind else 0
        if self.scroll_frames >= self.c.stable_frames:
            self.left = self.right = self.double = False
            self.started = None
            self.counts = dict.fromkeys(self.counts, 0)
            y = points[0][1] if kind == 'pinky' else (points[8][1] + points[12][1]) / 2
            if self.scroll_y is not None:
                delta = self.scroll_y - y
                if abs(delta) >= self.c.scroll_step:
                    steps = max(-4, min(4, int(delta / self.c.scroll_step)))
                    actions.append(('scroll', steps))
                    self.scroll_y -= steps * self.c.scroll_step
            else:
                self.scroll_y = y
            self.filtered = None
            return actions
        if not kind:
            self.scroll_y = None
        # The index tip is the pointer; margin makes the full screen reachable.
        m = self.c.margin
        target = tuple(max(0.0, min(1.0, (v-m)/(1-2*m))) for v in points[8][:2])
        # Freeze cursor before and during click pinches, and briefly afterward.
        # Index+pinky dragging is deliberately excluded so it can still move.
        drag_candidate = ratios['drag'] < (self.c.pinch_off if self.dragging else self.c.pinch_on)
        click_candidate = min(ratios[n] for n in ('left', 'right', 'double')) < self.c.pinch_off + 0.05
        if not (self.dragging or drag_candidate) and (click_candidate or self.left or self.right or self.double):
            self.freeze_until = now + self.c.click_freeze_seconds
        freeze = not (self.dragging or drag_candidate) and now < self.freeze_until
        if not freeze:
            a = self.c.smoothing
            if self.filtered is None:
                self.filtered = target
                actions.append(('move', *self.filtered))
            else:
                next_pos = tuple(a*x+(1-a)*y for x,y in zip(target,self.filtered))
                if hypot(target[0]-self.filtered[0], target[1]-self.filtered[1]) >= self.c.deadzone:
                    self.filtered = next_pos
                    actions.append(('move', *self.filtered))
        # A long thumb-index pinch also drags; release only after a stable opening.
        if self.dragging and self.drag_source == 'thumb':
            opening = ratios['left'] > self.c.pinch_off
            self.counts['left'] = self.counts['left'] + 1 if opening else 0
            if self.counts['left'] >= self.c.stable_frames:
                self.dragging = False
                self.drag_source = None
                self.left = False
                self.started = None
                self.counts['left'] = 0
                self.freeze_until = now + self.c.click_freeze_seconds
                actions.append(('up',))
            return actions
        # The index-pinky pinch has priority; it presses and holds the button.
        drag_desired = ratios['drag'] < (self.c.pinch_off if self.dragging else self.c.pinch_on)
        self.counts['drag'] = self.counts['drag'] + 1 if drag_desired != self.dragging else 0
        if self.counts['drag'] >= self.c.stable_frames:
            self.counts['drag'] = 0
            self.dragging = drag_desired
            if drag_desired:
                self.drag_source = 'pinky'
                self.started = None
                self.left = self.right = self.double = False
                for key in ('left', 'right', 'double'): self.counts[key] = 0
                actions.append(('down',))
            else:
                self.drag_source = None
                actions.append(('up',))
        # Suppress clicks during a drag or even its candidate frames.
        if self.dragging or drag_desired:
            self.started = None
            self.left = self.right = self.double = False
            for key in ('left', 'right', 'double'): self.counts[key] = 0
            return actions
        for name in ('double', 'right', 'left'):
            active = getattr(self, name)
            desired = ratios[name] < (self.c.pinch_off if active else self.c.pinch_on)
            if any(ratios[other] < self.c.pinch_on and ratios[other] < ratios[name]
                   for other in ('left', 'right', 'double') if other != name):
                desired = False
            if name == 'left':
                if active and not desired and self.left_release_started is None:
                    self.left_release_started = now
                elif desired:
                    self.left_release_started = None
            self.counts[name] = self.counts[name]+1 if desired != active else 0
            if self.counts[name] >= self.c.stable_frames:
                self.counts[name] = 0
                setattr(self, name, desired)
                if name in ('right', 'double') and desired:
                    self.started = None
                    actions.append((name,))
                if name == 'left':
                    if desired:
                        self.started = now
                    else:
                        if (self.started is not None and (self.left_release_started or now) - self.started < min(self.c.click_max_seconds, self.c.thumb_drag_seconds)
                                and not (self.right or self.double or ratios['right'] < self.c.pinch_on or ratios['double'] < self.c.pinch_on)):
                            actions.append(('click',))
                        self.started = None
        if (self.left and self.started is not None and not self.dragging
                and ratios['left'] < self.c.pinch_off
                and now - self.started >= self.c.thumb_drag_seconds):
            self.dragging = True
            self.drag_source = 'thumb'
            self.counts['left'] = 0
            actions.append(('down',))
        return actions

class NeutralGate:
    """Require a steady non-pinching hand after activation or tracking loss."""
    def __init__(self, threshold=0.425, frames=3):
        self.threshold = threshold
        self.frames = frames
        self.reset()

    def reset(self):
        self.count = 0
        self.ready = False

    def update(self, points):
        if self.ready:
            return True
        if len(points) != 21:
            self.reset()
            return False
        dist = lambda a, b: hypot(points[a][0]-points[b][0], points[a][1]-points[b][1])
        palm = max(dist(0, 9), 1e-6)
        neutral = all(dist(a,b)/palm > self.threshold for a,b in ((4,8),(4,12),(4,16),(8,20)))
        self.count = self.count+1 if neutral else 0
        self.ready = self.count >= self.frames
        return self.ready

class KeyboardGesture:
    """Left thumb+pinky: arm on release, trigger once per pinch."""
    def __init__(self, on=0.42, off=0.425, frames=2, cooldown=2.0):
        self.on, self.off, self.frames, self.cooldown = on, off, frames, cooldown
        self.last_action = float('-inf')
        self.reset()

    def reset(self):
        self.armed = False
        self.active = False
        self.count = 0

    def update(self, points, now):
        if len(points) != 21:
            self.reset()
            return False
        dist = lambda a,b: hypot(points[a][0]-points[b][0], points[a][1]-points[b][1])
        ratio = dist(4,20) / max(dist(0,9), 1e-6)
        if ratio > self.off:
            self.count = self.count + 1 if not self.armed else 0
            if self.count >= self.frames:
                self.armed = True
                self.active = False
                self.count = 0
            return False
        if self.armed and ratio < self.on:
            self.count += 1
            if self.count >= self.frames:
                self.count = 0
                self.armed = False
                self.active = True
                if now - self.last_action >= self.cooldown:
                    self.last_action = now
                    return True
        else:
            self.count = 0
        return False

class LeftControls:
    """Thumb with index: volume, middle: next, ring: previous, pinky: keyboard."""
    def __init__(self, on=.42, off=.425, frames=2):
        self.on, self.off, self.frames = on, off, frames
        self.reset()

    def reset(self):
        self.mode = None
        self.armed = False
        self.candidate = None
        self.count = 0
        self.anchor_y = None

    def update(self, p):
        if len(p) != 21:
            self.reset(); return []
        d = lambda a,b: hypot(p[a][0]-p[b][0],p[a][1]-p[b][1])
        palm = max(d(0,9), 1e-6)
        fingers = {'volume':8,'next':12,'previous':16,'keyboard':20}
        ratios = {name:d(4,idx)/palm for name,idx in fingers.items()}
        if self.mode:
            if ratios[self.mode] > self.off:
                self.reset()
                return []
            if self.mode == 'volume':
                y = (p[4][1]+p[8][1])/2
                delta = self.anchor_y - y
                if abs(delta) >= .025:
                    steps = min(3, int(abs(delta)/.025))
                    self.anchor_y -= steps*.025*(1 if delta>0 else -1)
                    return [('volumeup' if delta>0 else 'volumedown', steps)]
            return []
        if not self.armed:
            self.count = self.count+1 if min(ratios.values()) > self.off else 0
            if self.count >= self.frames:
                self.armed = True; self.count = 0
            return []
        name = min(ratios, key=ratios.get)
        if ratios[name] >= self.on:
            self.candidate = None; self.count = 0
            return []
        self.count = self.count+1 if name == self.candidate else 1
        self.candidate = name
        if self.count < self.frames: return []
        self.mode = name; self.armed = False; self.count = 0
        if name == 'volume':
            self.anchor_y = (p[4][1]+p[8][1])/2
            return []
        return [(name,)]

class DualZoom:
    """Both index-thumb pinches: distance between hands controls zoom."""
    def __init__(self, on=.42, off=.425):
        self.on, self.off = on, off
        self.active = False
        self.anchor = None

    def reset(self):
        self.active = False
        self.anchor = None

    def update(self, left, right, can_start):
        if not left or not right or len(left)!=21 or len(right)!=21:
            self.reset(); return []
        def ratio(p):
            return hypot(p[4][0]-p[8][0],p[4][1]-p[8][1])/max(hypot(p[0][0]-p[9][0],p[0][1]-p[9][1]),1e-6)
        threshold = self.off if self.active else self.on
        if not (ratio(left)<threshold and ratio(right)<threshold):
            self.reset(); return []
        if not self.active:
            if not can_start: return []
            self.active = True
            self.anchor = hypot(left[0][0]-right[0][0], left[0][1]-right[0][1])
            return []
        distance = hypot(left[0][0]-right[0][0], left[0][1]-right[0][1])
        delta = distance-self.anchor
        if abs(delta) >= .06:
            self.anchor = distance
            return [('zoom_in' if delta>0 else 'zoom_out',)]
        return []

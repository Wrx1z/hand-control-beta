import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

from .engine import Engine, Settings, NeutralGate, LeftControls, DualZoom

MODEL_URL = 'https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task'
HAND_CONNECTIONS = ((0,1),(1,2),(2,3),(3,4),(0,5),(5,6),(6,7),(7,8),
                    (5,9),(9,10),(10,11),(11,12),(9,13),(13,14),(14,15),(15,16),
                    (13,17),(17,18),(18,19),(19,20),(0,17))

def anatomical_hand(label):
    # Tasks API reports handedness for its input; input is mirrored below.
    return {'left': 'right', 'right': 'left'}.get(label.lower(), 'unknown')


def nearest_hand_indices(hands, width, height, limit=2):
    """Rank by wrist-to-middle-knuckle size in frame-height units, not identity."""
    from math import hypot
    aspect = width / max(height, 1)
    ranked = []
    for index, hand in enumerate(hands):
        if len(hand) < 10:
            continue
        size = hypot((hand[0].x - hand[9].x) * aspect, hand[0].y - hand[9].y)
        ranked.append((size, index))
    return [index for _, index in sorted(ranked, reverse=True)[:limit]]


def gesture_label(engine, action=None):
    names = {'click': 'LEFT CLICK', 'right': 'RIGHT CLICK', 'double': 'DOUBLE CLICK',
             'down': 'DRAG', 'up': 'RELEASE', 'scroll': 'SCROLL'}
    if engine.dragging:
        return 'DRAG'
    if engine.scroll_frames >= engine.c.stable_frames:
        return 'SCROLL'
    if engine.left:
        return 'LEFT CLICK'
    if engine.right:
        return 'RIGHT CLICK'
    if engine.double:
        return 'DOUBLE CLICK'
    return names.get(action, 'RIGHT CONTROL')


def make_help_panel(width):
    """Pre-render Cyrillic once; OpenCV putText does not support Russian."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    paths = [Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts' / 'arial.ttf',
             Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')]
    font = next((ImageFont.truetype(str(path), 16) for path in paths if path.exists()), None)
    if font is None:
        font = ImageFont.load_default()
    lines = ['ПРАВАЯ: указательный — курсор',
             'Большой + указательный: клик; 0,3 сек — перетаскивание',
             'Указательный + мизинец — перетаскивание',
             'Большой + средний — правый клик; + безымянный — двойной',
             'Мизинец вверх, двигать руку — скролл',
             'ЛЕВАЯ: большой + указательный и движение — громкость',
             'Большой + средний — следующий трек',
             'Большой + безымянный — предыдущий трек',
             'Большой + мизинец — экранная клавиатура',
             'ОБЕ: большой + указательный, разводить/сводить — зум',
             'H — справка | ПРОБЕЛ — пауза | Q/ESC — выход']
    image = Image.new('RGB', (width, 215), (20,20,20))
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(lines):
        draw.text((8, i*19), line, font=font, fill=(255,255,255))
    return np.asarray(image).copy()

MODEL = Path(__file__).resolve().parent.parent / 'models' / 'hand_landmarker.task'

def get_model():
    if not MODEL.exists():
        MODEL.parent.mkdir(parents=True, exist_ok=True)
        temp = MODEL.with_suffix('.download')
        print('Downloading MediaPipe hand model (~8 MB)...')
        try:
            urllib.request.urlretrieve(MODEL_URL, temp)
            temp.replace(MODEL)
        finally:
            temp.unlink(missing_ok=True)
    return MODEL



def screen_position(x, y, width, height):
    """Map normalized coordinates onto the entire screen, including corners."""
    return (max(0, min(width - 1, round(x * (width - 1)))),
            max(0, min(height - 1, round(y * (height - 1)))))


def open_windows_keyboard():
    # ShellExecute can ask for UAC consent; do not bypass Windows elevation.
    os.startfile('osk.exe')


def main():
    parser = argparse.ArgumentParser(description='Webcam hand mouse. Dry-run by default.')
    parser.add_argument('--live', action='store_true', help='enable real mouse input (starts paused)')
    parser.add_argument('--camera', type=int, default=0)
    parser.add_argument('--width', type=int, default=640, help='requested camera width')
    parser.add_argument('--height', type=int, default=480, help='requested camera height')
    parser.add_argument('--hand', choices=('right', 'left'), default='right', help='hand used for mouse control (default: right)')
    parser.add_argument('--config', default='config.json')
    args = parser.parse_args()
    cfg = json.loads(Path(args.config).read_text(encoding='utf-8')) if Path(args.config).exists() else {}
    cfg.pop('min_palm_size', None)  # Old configs: no minimum hand-size filter.
    settings = Settings(**cfg)
    if not (0 <= settings.margin < .5 and 0 < settings.smoothing <= 1 and 0 < settings.pinch_on < settings.pinch_off and settings.stable_frames >= 1 and settings.click_max_seconds > 0 and 0 <= settings.deadzone < 0.1 and 0 <= settings.click_freeze_seconds <= 2 and settings.thumb_drag_seconds > 0 and 0.001 <= settings.scroll_step <= 0.1):
        raise ValueError('Invalid configuration; see README')
    import cv2
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import HandLandmarker, HandLandmarkerOptions, RunningMode
    mouse = None
    if args.live:
        import pyautogui as mouse
        mouse.FAILSAFE = False
        mouse.PAUSE = 0
    model = get_model()
    opts = HandLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(model)), running_mode=RunningMode.VIDEO, num_hands=4, min_hand_detection_confidence=0.6, min_hand_presence_confidence=0.6, min_tracking_confidence=0.6)
    cap = cv2.VideoCapture(args.camera)
    if not cap.isOpened():
        cap.release()
        raise RuntimeError(f'Cannot open camera {args.camera}; check permissions or --camera')
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    engine = Engine(settings)
    left_controls = LeftControls(settings.pinch_on, settings.pinch_off, settings.stable_frames)
    zoom = DualZoom(settings.pinch_on, settings.pinch_off)
    help_panel = None
    last_left_action = ''
    last_left_time = float('-inf')
    gate = NeutralGate(settings.pinch_off)
    previous_frame = time.monotonic()
    fps = 0.0
    enabled = False
    down = False
    last_ms = -1
    status = 'none'
    stop_requested = False
    last_action = None
    last_action_time = 0.0
    show_help = False
    cv2.namedWindow('Hand Control')
    def on_mouse(event, x, y, flags, userdata):
        nonlocal stop_requested
        if event == cv2.EVENT_LBUTTONDOWN and 10 <= x <= 170 and 75 <= y <= 115:
            stop_requested = True
    cv2.setMouseCallback('Hand Control', on_mouse)
    def release():
        nonlocal down
        if down and mouse:
            mouse.mouseUp()
        down = False
        engine.lost()
        gate.reset()
    try:
        with HandLandmarker.create_from_options(opts) as tracker:
            while True:
                ok, frame = cap.read()
                if not ok:
                    print('Camera frame unavailable; stopping.', file=sys.stderr)
                    break
                frame = cv2.flip(frame, 1)
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                ts = max(last_ms+1, int(time.monotonic()*1000)); last_ms = ts
                result = tracker.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts)
                status = 'no hand'
                control_hand = None
                left_hand = None
                left_label_pos = None
                control_label_position = None
                frame_action = None
                h, w = frame.shape[:2]
                nearest = nearest_hand_indices(result.hand_landmarks, w, h)
                for i in nearest:
                    hand = result.hand_landmarks[i]
                    categories = result.handedness[i] if i < len(result.handedness) else []
                    label_hand = anatomical_hand(categories[0].category_name) if categories else 'unknown'
                    is_control = label_hand == args.hand and control_hand is None
                    if label_hand == 'left' and left_hand is None:
                        left_hand = hand
                    if is_control:
                        control_hand = hand
                    color = (50, 230, 80) if is_control else (255, 200, 0)
                    for a, b in HAND_CONNECTIONS:
                        cv2.line(frame, (int(hand[a].x*w), int(hand[a].y*h)), (int(hand[b].x*w), int(hand[b].y*h)), color, 1, cv2.LINE_AA)
                    for p in hand:
                        cv2.circle(frame, (int(p.x*w), int(p.y*h)), 3, color, -1)
                    wrist = hand[0]
                    label_pos = (max(0, int(wrist.x*w)-45), min(h-5, max(135, int(wrist.y*h))))
                    if label_hand == 'left':
                        left_label_pos = label_pos
                    if is_control:
                        control_label_position = label_pos
                    elif label_hand != 'left':
                        cv2.putText(frame, label_hand.upper(), label_pos,
                                    cv2.FONT_HERSHEY_SIMPLEX, .5, (0,0,0), 4, cv2.LINE_AA)
                        cv2.putText(frame, label_hand.upper(), label_pos,
                                    cv2.FONT_HERSHEY_SIMPLEX, .5, (255,255,255), 1, cv2.LINE_AA)
                zoom_was_active = zoom.active
                left_points = [(p.x, p.y) for p in left_hand] if left_hand else None
                right_points = [(p.x, p.y) for p in control_hand] if control_hand else None
                zoom_actions = zoom.update(left_points, right_points,
                    enabled and args.hand == 'right' and gate.ready and (left_controls.armed or left_controls.mode == 'volume')) if enabled and args.hand == 'right' else []
                if not enabled or args.hand != 'right':
                    zoom.reset()
                if zoom.active or zoom_was_active:
                    release()  # Cancel pending click and release drag; never click on zoom exit.
                    left_controls.reset()
                for action in zoom_actions:
                    status = action[0].upper()
                    last_left_action = status
                    last_left_time = time.monotonic()
                    if mouse:
                        mouse.hotkey('ctrl', '=' if action[0] == 'zoom_in' else '-')
                if control_hand is not None:
                    status = args.hand + ' hand'
                    points = [(p.x,p.y) for p in control_hand]
                    if enabled and not zoom.active and not zoom_was_active and not gate.update(points):
                        status = 'open hand to start'
                    if enabled and not zoom.active and not zoom_was_active and gate.ready:
                        for action in engine.update(points, time.monotonic()):
                            kind = action[0]
                            if kind != 'move':
                                status = kind
                                frame_action = kind
                                last_action = kind
                                last_action_time = time.monotonic()
                            if mouse:
                                if kind == 'move':
                                    sw,sh = mouse.size()
                                    mouse.moveTo(*screen_position(action[1], action[2], sw, sh))
                                elif kind == 'click': mouse.click()
                                elif kind == 'right': mouse.click(button='right')
                                elif kind == 'double': mouse.doubleClick(interval=0.1)
                                elif kind == 'scroll': mouse.scroll(action[1])
                                elif kind == 'down': mouse.mouseDown(); down = True
                                elif kind == 'up': mouse.mouseUp(); down = False
                else:
                    status = args.hand + ' hand not found'
                    release()
                # Left actions run independently; zoom takes precedence.
                if enabled and args.hand == 'right' and left_points and not zoom.active and not zoom_was_active:
                    for action in left_controls.update(left_points):
                        kind = action[0]
                        last_left_action = {'keyboard':'KEYBOARD', 'next':'NEXT TRACK', 'previous':'PREV TRACK',
                                            'volumeup':'VOLUME UP', 'volumedown':'VOLUME DOWN'}[kind]
                        last_left_time = time.monotonic()
                        status = last_left_action + ('' if mouse else ' (TEST)')
                        if mouse:
                            if kind == 'keyboard':
                                if sys.platform == 'win32':
                                    try:
                                        open_windows_keyboard()
                                    except OSError as exc:
                                        print(f'Cannot open Windows keyboard: {exc}. Open it from Windows Accessibility settings.', file=sys.stderr)
                                else:
                                    print('On-screen keyboard gesture is supported on Windows only.', file=sys.stderr)
                            elif kind in ('volumeup', 'volumedown'):
                                mouse.press(kind, presses=action[1], interval=0.03)
                            elif kind == 'next': mouse.press('nexttrack')
                            elif kind == 'previous': mouse.press('prevtrack')
                elif not zoom.active and not zoom_was_active:
                    left_controls.reset()
                if left_label_pos is not None and args.hand != 'left':
                    mode_labels = {'volume':'VOLUME', 'next':'NEXT TRACK', 'previous':'PREV TRACK', 'keyboard':'KEYBOARD'}
                    if zoom.active:
                        left_text = 'ZOOM'
                    elif time.monotonic() - last_left_time < .7:
                        left_text = last_left_action
                    else:
                        left_text = mode_labels.get(left_controls.mode, 'LEFT')
                    cv2.putText(frame, left_text, left_label_pos, cv2.FONT_HERSHEY_SIMPLEX, .55, (0,0,0), 4, cv2.LINE_AA)
                    cv2.putText(frame, left_text, left_label_pos, cv2.FONT_HERSHEY_SIMPLEX, .55, (255,255,255), 1, cv2.LINE_AA)
                if control_label_position is not None:
                    if zoom.active:
                        hand_text = 'ZOOM'
                    elif enabled and gate.ready:
                        recent = frame_action or (last_action if time.monotonic() - last_action_time < .7 else None)
                        hand_text = gesture_label(engine, recent)
                        if hand_text == 'RIGHT CONTROL':
                            hand_text = args.hand.upper() + ' CONTROL'
                    else:
                        hand_text = args.hand.upper() + ' CONTROL'
                    cv2.putText(frame, hand_text, control_label_position,
                                cv2.FONT_HERSHEY_SIMPLEX, .55, (0,0,0), 4, cv2.LINE_AA)
                    cv2.putText(frame, hand_text, control_label_position,
                                cv2.FONT_HERSHEY_SIMPLEX, .55, (255,255,255), 1, cv2.LINE_AA)
                now_frame = time.monotonic()
                instant_fps = 1.0 / max(0.001, now_frame - previous_frame)
                fps = instant_fps if fps == 0 else fps * .9 + instant_fps * .1
                previous_frame = now_frame
                label = ('LIVE' if mouse else 'DRY RUN') + (' | ACTIVE' if enabled else ' | PAUSED')
                # Shadowed text stays readable without opaque panels covering the camera.
                header = f'{label} | {fps:.0f} FPS'
                detail = f'{status} | SPACE pause | H help | Q stop'
                for text, pos, scale in ((header, (12,26), .65), (detail, (12,52), .5)):
                    cv2.putText(frame, text, pos, cv2.FONT_HERSHEY_SIMPLEX, scale, (0,0,0), 4, cv2.LINE_AA)
                    cv2.putText(frame, text, pos, cv2.FONT_HERSHEY_SIMPLEX, scale, (255,255,255), 1, cv2.LINE_AA)
                # Keep the emergency button conspicuous and clickable.
                cv2.rectangle(frame, (10,75), (170,115), (0,0,200), -1)
                cv2.putText(frame, 'STOP [Q]', (20,101), cv2.FONT_HERSHEY_SIMPLEX, .65, (255,255,255), 2, cv2.LINE_AA)
                if show_help:
                    if help_panel is None:
                        help_panel = make_help_panel(680)
                    cv2.imshow('Hand Control - Help', help_panel)
                cv2.imshow('Hand Control', frame)
                key = cv2.waitKey(1) & 0xff
                if stop_requested or key in (27, ord('q'), ord('Q')): break
                if key in (ord('h'), ord('H')):
                    show_help = not show_help
                    if not show_help:
                        cv2.destroyWindow('Hand Control - Help')
                if key == 32:
                    release()
                    enabled = not enabled
    finally:
        try:
            release()
        finally:
            cap.release()
            cv2.destroyAllWindows()

if __name__ == '__main__':
    main()

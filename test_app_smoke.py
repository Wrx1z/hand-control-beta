"""Run one frame of the application with mocked camera, model and GUI."""
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock
import numpy as np
import pytest


@pytest.mark.parametrize("with_hand", [False, True])
def test_app_first_frame(monkeypatch, with_hand):
    from handcontrol import __main__ as app
    import mediapipe as mp
    import cv2
    from mediapipe.tasks.python.vision import HandLandmarker

    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    camera = MagicMock()
    camera.isOpened.return_value = True
    camera.read.return_value = (True, frame)
    tracker = MagicMock()
    points = [SimpleNamespace(x=0.5, y=0.5) for _ in range(21)]
    points[9] = SimpleNamespace(x=0.5, y=0.3)
    tracker.detect_for_video.return_value = (SimpleNamespace(hand_landmarks=[points], handedness=[[SimpleNamespace(category_name="Left")]]) if with_hand else SimpleNamespace(hand_landmarks=[], handedness=[]))
    context = MagicMock()
    context.__enter__.return_value = tracker
    monkeypatch.setattr(HandLandmarker, 'create_from_options', lambda options: context)
    monkeypatch.setattr(app, 'get_model', lambda: 'unused.task')
    monkeypatch.setattr(cv2, 'VideoCapture', lambda index: camera)
    monkeypatch.setattr(cv2, 'namedWindow', lambda *args: None)
    monkeypatch.setattr(cv2, 'setMouseCallback', lambda *args: None)
    monkeypatch.setattr(cv2, 'imshow', lambda *args: None)
    monkeypatch.setattr(cv2, 'destroyAllWindows', lambda: None)
    monkeypatch.setattr(cv2, 'waitKey', lambda delay: 27)
    monkeypatch.setattr(sys, 'argv', ['handcontrol'])
    app.main()
    camera.release.assert_called_once()
    tracker.detect_for_video.assert_called_once()


def test_mirrored_tasks_handedness_is_inverted():
    from handcontrol.__main__ import anatomical_hand
    assert anatomical_hand('Left') == 'right'
    assert anatomical_hand('Right') == 'left'
    assert anatomical_hand('') == 'unknown'


def test_gesture_label_shows_active_and_recent_action():
    from handcontrol.engine import Engine
    from handcontrol.__main__ import gesture_label
    engine = Engine()
    assert gesture_label(engine) == 'RIGHT CONTROL'
    engine.left = True
    assert gesture_label(engine) == 'LEFT CLICK'
    engine.left = False
    assert gesture_label(engine, 'click') == 'LEFT CLICK'
    engine.dragging = True
    assert gesture_label(engine) == 'DRAG'


def test_help_panel_cyrillic():
    from handcontrol.__main__ import make_help_panel
    assert make_help_panel(640).shape == (215, 640, 3)


def test_nearest_hand_selection_keeps_small_hands():
    from handcontrol.__main__ import nearest_hand_indices
    def landmarks(size):
        p = [SimpleNamespace(x=.5, y=.5) for _ in range(21)]
        p[9] = SimpleNamespace(x=.5, y=.5-size)
        return p
    hands = [landmarks(.03), landmarks(.01), landmarks(.08), landmarks(.05)]
    assert nearest_hand_indices(hands, 640, 480) == [2, 3]
    assert nearest_hand_indices([landmarks(.01)], 640, 480) == [0]
    assert nearest_hand_indices([], 640, 480) == []


def test_generated_cursor_positions_include_corners():
    from handcontrol.__main__ import screen_position
    assert screen_position(0,0,1920,1080) == (0,0)
    assert screen_position(1,1,1920,1080) == (1919,1079)
    assert screen_position(.5,.5,1920,1080) == (960,540)


def test_keyboard_opens_with_windows_shell(monkeypatch):
    import os
    from handcontrol.__main__ import open_windows_keyboard
    open_file = MagicMock()
    monkeypatch.setattr(os, 'startfile', open_file, raising=False)
    open_windows_keyboard()
    open_file.assert_called_once_with('osk.exe')

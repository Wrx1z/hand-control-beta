from handcontrol.engine import Engine, Settings

def hand(left=False, right=False):
    p = [(0.5, 0.5)] * 21
    p[0] = (.5, .8); p[9] = (.5, .4)
    p[8] = (.4, .3); p[12] = (.65, .3); p[16] = (.8, .3); p[20] = (.95, .3)
    p[4] = (.4, .3) if left else ((.65, .3) if right else (.5, .6))
    return p

def run(e, points, start=0):
    return [a for i in range(3) for a in e.update(points, start+i*.05)]

def test_click_once_on_release():
    e=Engine(); run(e, hand()); run(e,hand(left=True),1)
    assert ('click',) in run(e,hand(),1.16)
    assert ('click',) not in run(e,hand(),2)

def test_drag_released_on_hand_loss():
    e=Engine(); p=hand(); p[20]=p[8]
    assert ('down',) in run(e,p,1)
    assert e.lost() == [('up',)]
    assert e.lost() == []


def test_drag_release_and_no_extra_click():
    e=Engine(); p=hand(); p[20]=p[8]
    assert ('down',) in run(e,p,1)
    assert ('down',) not in run(e,p,1.5)
    actions=run(e,hand(),2)
    assert ('up',) in actions and ('click',) not in actions


def test_long_thumb_index_triggers_drag():
    e=Engine(); run(e,hand(left=True),1)
    assert ('down',) in run(e,hand(left=True),2)
    assert ('up',) in run(e,hand(),3)

def test_right_click_once():
    e=Engine(); assert ('right',) in run(e, hand(right=True),1)
    assert ('right',) not in run(e, hand(right=True),2)
    assert ('click',) not in run(e,hand(),3)

def test_unstable_pinch_does_not_click():
    e=Engine(); e.update(hand(left=True),0); run(e,hand(),1)
    assert ('click',) not in run(e,hand(),2)

def test_move_clamped():
    e=Engine(); p=hand(); p[8]=(-1,2)
    assert e.update(p,0)[0] == ('move',0.0,1.0)

def test_no_click_on_loss_during_pinch():
    e=Engine(); run(e,hand(left=True),1)
    assert e.lost() == []


def test_double_click_once():
    e=Engine(); p=hand(); p[4]=p[16]
    assert ('double',) in run(e,p,1)
    assert ('double',) not in run(e,p,2)


def test_scroll_and_no_cursor_move():
    e=Engine(); p=hand(); p[6]=(.4,.5); p[10]=(.65,.5)
    p[14]=(.8,.3); p[16]=(.8,.6); p[18]=(.9,.3); p[20]=(.9,.6)
    run(e,p,1)
    p[8]=(.4,.2); p[12]=(.65,.2)
    actions=e.update(p,2)
    assert any(a[0]=='scroll' and a[1]>0 for a in actions)
    assert not any(a[0]=='move' for a in actions)


def test_switch_to_right_does_not_create_left_click():
    e=Engine(); run(e,hand(left=True),1)
    actions=run(e,hand(right=True),1.3)
    assert ('click',) not in actions
    assert ('right',) in actions

def test_neutral_gate_blocks_pinch_and_resets():
    from handcontrol.engine import NeutralGate
    gate = NeutralGate(frames=3)
    assert not gate.update(hand(left=True))
    assert not gate.update(hand())
    assert not gate.update(hand())
    assert gate.update(hand())
    gate.reset()
    assert not gate.update(hand(left=True))


def test_two_stable_frames_click_with_default_settings():
    e = Engine()
    assert e.c.stable_frames == 2
    e.update(hand(left=True), 1.0)
    e.update(hand(left=True), 1.05)
    e.update(hand(), 1.1)
    assert ('click',) in e.update(hand(), 1.15)


def test_two_stable_frames_start_drag():
    e = Engine()
    p = hand(); p[20] = p[8]
    assert ('down',) not in e.update(p, 1.0)
    assert ('down',) in e.update(p, 1.05)


def test_small_pinch_release_detected():
    e = Engine()
    p = hand(left=True)
    e.update(p, 1.0); e.update(p, 1.05)
    # Palm length is 0.4: a distance of 0.20 is 0.50 palm lengths,
    # above the release threshold but below the old threshold (0.60).
    p[4] = (p[8][0], p[8][1] + 0.20)
    e.update(p, 1.1)
    assert ('click',) in e.update(p, 1.15)


def test_pinch_hysteresis_prevents_noise_release():
    e = Engine()
    p = hand(left=True)
    e.update(p, 1.0); e.update(p, 1.05)
    p[4] = (p[8][0], p[8][1] + 0.169)  # 0.4225 palm lengths
    assert ('click',) not in e.update(p, 1.1)
    assert ('click',) not in e.update(p, 1.15)


def test_click_freezes_cursor_during_and_after_pinch():
    e = Engine(); e.update(hand(), 1.0)
    p = hand(left=True)
    p[8] = (.6, .25); p[4] = p[8]
    assert not any(a[0] == 'move' for a in e.update(p, 1.1))
    e.update(p, 1.15)
    released = hand(); released[8] = (.6, .25)
    assert not any(a[0] == 'move' for a in e.update(released, 1.2))
    assert not any(a[0] == 'move' for a in e.update(released, 1.25))
    assert any(a[0] == 'move' for a in e.update(released, 2.0))


def test_drag_still_moves_cursor():
    e = Engine(); e.update(hand(), 1.0)
    p=hand(); p[8] = (.6, .25); p[20]=p[8]
    actions = e.update(p, 1.1) + e.update(p, 1.15)
    assert ('down',) in actions
    p[8]=(.75,.2); p[20]=p[8]
    assert any(a[0] == 'move' for a in e.update(p,1.2))


def test_cursor_deadzone_ignores_small_jitter():
    e = Engine(); p=hand(); e.update(p, 1.0)
    p[8] = (.401, .301)
    assert not any(a[0] == 'move' for a in e.update(p, 1.1))


def test_keyboard_gesture_fires_once_after_neutral():
    from handcontrol.engine import KeyboardGesture
    g = KeyboardGesture()
    neutral = hand()
    pinch = hand(); pinch[4] = pinch[20]
    assert not g.update(pinch, 0)
    assert not g.update(neutral, 0.1)
    assert not g.update(neutral, 0.2)
    assert not g.update(pinch, 0.3)
    assert g.update(pinch, 0.4)
    assert not g.update(pinch, 3)
    g.update(neutral, 3.1); g.update(neutral, 3.2)
    assert not g.update(pinch, 3.3)
    assert g.update(pinch, 3.4)


def test_keyboard_reset_requires_open_hand():
    from handcontrol.engine import KeyboardGesture
    g = KeyboardGesture(); p = hand(); g.update(p, 0); g.update(p, .1)
    g.reset(); p[4] = p[20]
    assert not g.update(p, 1) and not g.update(p, 1.1)


def test_left_commands_once_per_pinch_and_release():
    from handcontrol.engine import LeftControls
    g=LeftControls(); neutral=hand()
    g.update(neutral); g.update(neutral)
    p=hand(); p[4]=p[12]
    assert g.update(p)==[]
    assert g.update(p)==[('next',)]
    assert g.update(p)==[]
    g.update(neutral); g.update(neutral); g.update(neutral)
    p=hand(); p[4]=p[16]
    assert g.update(p)==[]
    assert g.update(p)==[('previous',)]


def test_left_volume_up_and_down():
    from handcontrol.engine import LeftControls
    g=LeftControls(); p=hand(); g.update(p); g.update(p)
    p=hand(left=True); g.update(p); g.update(p)
    p[4]=(p[4][0],p[4][1]-.04); p[8]=(p[8][0],p[8][1]-.04)
    assert g.update(p)[0][0]=='volumeup'
    p[4]=(p[4][0],p[4][1]+.08); p[8]=(p[8][0],p[8][1]+.08)
    assert g.update(p)[0][0]=='volumedown'


def test_dual_zoom_requires_arming_and_stops_on_release():
    from handcontrol.engine import DualZoom
    g=DualZoom(); left=hand(left=True); right=hand(left=True)
    left[0]=(.2,.8); left[9]=(.2,.4)
    right[0]=(.7,.8); right[9]=(.7,.4)
    assert g.update(left,right,False)==[] and not g.active
    assert g.update(left,right,True)==[] and g.active
    right[0]=(.8,.8); right[9]=(.8,.4)
    assert g.update(left,right,False)==[('zoom_in',)]
    right[0]=(.65,.8); right[9]=(.65,.4)
    assert g.update(left,right,False)==[('zoom_out',)]
    right[4]=(.9,.6)
    assert g.update(left,right,False)==[] and not g.active


def test_scroll_responds_to_small_movement():
    e=Engine(); p=hand(); p[6]=(.4,.5); p[10]=(.65,.5)
    p[14]=(.8,.3); p[16]=(.8,.6); p[18]=(.9,.3); p[20]=(.9,.6)
    run(e,p,1)
    p[8]=(.4,.285); p[12]=(.65,.285)
    assert any(a[0]=='scroll' and a[1]>0 for a in e.update(p,2))


def test_thumb_index_held_point_three_seconds_starts_and_releases_drag():
    e = Engine(); p = hand(left=True)
    e.update(p, 1.0); e.update(p, 1.05)
    assert ('down',) not in e.update(p, 1.3)
    assert ('down',) in e.update(p, 1.36)
    assert e.dragging and e.drag_source == 'thumb'
    p[8] = (.6, .25); p[4] = p[8]
    assert any(a[0] == 'move' for a in e.update(p, 4.2))
    opened = hand(); e.update(opened, 4.3)
    actions = e.update(opened, 4.35)
    assert ('up',) in actions and ('click',) not in actions
    assert not e.dragging


def test_thumb_drag_loss_releases_button():
    e = Engine(); p=hand(left=True)
    e.update(p, 1); e.update(p, 1.1)
    assert ('down',) in e.update(p, 4.2)
    assert e.lost() == [('up',)]


def test_hold_longer_than_threshold_triggers_drag():
    e=Engine(); p=hand(left=True)
    e.update(p, 1); e.update(p, 1.1)
    assert ('down',) in e.update(p, 1.41)
    e.update(hand(), 1.5)
    actions=e.update(hand(), 1.55)
    assert ('up',) in actions and ('click',) not in actions


def pinky_scroll_hand(yshift=0):
    p=hand()
    p[0]=(.5,.8+yshift); p[9]=(.5,.4+yshift)
    p[4]=(.2,.55+yshift)
    p[6]=(.35,.45+yshift); p[8]=(.35,.65+yshift)
    p[10]=(.48,.45+yshift); p[12]=(.48,.65+yshift)
    p[14]=(.60,.45+yshift); p[16]=(.60,.65+yshift)
    p[18]=(.75,.45+yshift); p[20]=(.75,.25+yshift)
    return p


def test_pinky_scroll_small_motion_both_directions():
    e=Engine(); p=pinky_scroll_hand()
    e.update(p,1); e.update(p,1.05)
    up=e.update(pinky_scroll_hand(-.010),1.1)
    assert any(a[0]=='scroll' and a[1]>0 for a in up)
    assert not any(a[0]=='move' for a in up)
    down=e.update(pinky_scroll_hand(.010),1.15)
    assert any(a[0]=='scroll' and a[1]<0 for a in down)


def test_index_pinky_pinch_remains_drag_not_scroll():
    e=Engine(); p=pinky_scroll_hand(); p[20]=p[8]
    actions=e.update(p,1)+e.update(p,1.1)
    assert ('down',) in actions
    assert not any(a[0]=='scroll' for a in actions)


def test_pinky_scroll_accumulates_subthreshold_motion():
    e=Engine(); p=pinky_scroll_hand()
    e.update(p,1); e.update(p,1.1)
    assert not any(a[0]=='scroll' for a in e.update(pinky_scroll_hand(-.004),1.2))
    assert any(a[0]=='scroll' for a in e.update(pinky_scroll_hand(-.009),1.3))

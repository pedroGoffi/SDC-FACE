from sdc_face.expressions import EXPRESSION_NAMES, Expression
from sdc_face.face import render_expression, transition


def test_all_expressions_render_fixed_frame():
    for name in EXPRESSION_NAMES:
        frame = render_expression(name)
        assert frame.expression == Expression(name)
        assert (frame.width, frame.height) == (128, 40)
        assert (frame.pixel_width, frame.pixel_height) == (128, 80)
        roles = {cell.role for row in frame.cells for cell in row}
        assert "eye" in roles or "eye_highlight" in roles
        assert "mouth" in roles
        assert "hair" in roles


def test_blink_changes_eye_pixels():
    open_frame = render_expression(Expression.HAPPY)
    closed_frame = render_expression(Expression.HAPPY, blink=True)
    assert open_frame.cells != closed_frame.cells


def test_transition_reaches_target_frame():
    start = render_expression("neutral")
    end = render_expression("angry")
    assert transition(start, end, 1.0).cells == end.cells
    middle = transition(start, end, 0.5)
    assert middle.cells != start.cells
    assert middle.cells != end.cells


def test_rotation_and_speech_have_visible_effect():
    front = render_expression("cyn", yaw=0)
    side = render_expression("cyn", yaw=90)
    back = render_expression("cyn", yaw=180)
    speaking = render_expression("cyn", mouth_open=1)
    assert front.cells != side.cells != back.cells
    assert front.cells != speaking.cells
    assert not any(cell.role.startswith("eye") or cell.role == "mouth"
                   for row in back.cells for cell in row)


def test_each_emotion_has_a_distinct_face():
    frames = [render_expression(name).cells for name in EXPRESSION_NAMES]
    assert len(set(frames)) == len(EXPRESSION_NAMES)


def test_cyn_silhouette_has_asymmetric_hair_and_bow():
    frame = render_expression("cyn")
    roles = {cell.role for row in frame.cells for cell in row}
    assert {"hair_lock", "bow", "headband", "eye", "mouth"} <= roles
    bow_left = sum(cell.role == "bow" for row in frame.cells for cell in row[:frame.width // 2])
    bow_right = sum(cell.role == "bow" for row in frame.cells for cell in row[frame.width // 2:])
    assert bow_right > bow_left


def test_large_terminal_resolution_keeps_face_features():
    frame = render_expression("cyn_mad", width=160, height=96)
    assert (frame.width, frame.height) == (160, 48)
    roles = {cell.role for row in frame.cells for cell in row}
    assert {"eye", "mouth", "hair_lock", "headband"} <= roles


def test_stream_events_update_expression_text_and_mouth():
    from sdc_face.stream import FaceState

    state = FaceState()
    state.apply({"type": "token", "text": "Olá"}, now=10)
    state.apply({"type": "token", "text": " Pedro"}, now=10.1)
    state.apply({"type": "expression", "value": "cyn_curious"}, now=10.1)
    assert state.speech == "Olá Pedro"
    assert state.expression == Expression.CYN_CURIOUS
    assert state.mouth(10.2) > 0
    state.apply({"type": "audio_level", "value": 0.8}, now=10.2)
    assert state.mouth(10.3) == 0.8


def test_invalid_expression_has_useful_message():
    try:
        render_expression("unknown")
    except ValueError as error:
        assert "expressão desconhecida" in str(error)
        assert "neutral" in str(error)
    else:
        raise AssertionError("render_expression deveria rejeitar expressão desconhecida")

"""Mudanças visíveis do rig facial em resolução de terminal."""

from collections import Counter
import unittest

from sdc_face.face import _render_pixels
from sdc_face.stream import FaceState


def roles(expression, **kwargs):
    _, pixels_roles, _ = _render_pixels(expression, width=128, height=80, **kwargs)
    return Counter(role for row in pixels_roles for role in row)


class ExpressionRigTest(unittest.TestCase):
    def test_happy_uses_lids_and_broad_teeth_smile(self):
        neutral, happy = roles("cyn"), roles("cyn_happy")
        self.assertLess(happy["eye"], neutral["eye"])
        self.assertGreater(happy["mouth"], neutral["mouth"])
        self.assertGreater(happy["teeth"], 0)

    def test_worry_and_focus_move_brows(self):
        self.assertGreater(roles("cyn_anxious")["brow"], 0)
        self.assertGreater(roles("cyn_determined")["brow"], 0)
        self.assertEqual(roles("cyn")["brow"], 0)

    def test_speech_opens_mouth_and_blink_closes_eyes(self):
        closed, open_mouth = roles("cyn_speaking"), roles("cyn_speaking", mouth_open=1)
        self.assertGreater(open_mouth["mouth"], closed["mouth"])
        self.assertLess(roles("cyn", blink=True)["eye"], roles("cyn")["eye"])

    def test_stream_can_drive_pose_and_blink(self):
        state = FaceState()
        for kind, value in (("yaw", 18), ("pitch", -6), ("blink", True),
                            ("mouth_open", 0.7)):
            state.apply({"type": kind, "value": value})
        self.assertEqual((state.yaw, state.pitch, state.blink), (18, -6, True))
        self.assertEqual(state.mouth(0), 0.7)


if __name__ == "__main__":
    unittest.main()

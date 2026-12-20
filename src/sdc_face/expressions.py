"""Estados emocionais disponíveis para o rosto da SDC."""

from enum import StrEnum


class Expression(StrEnum):
    NEUTRAL = "neutral"
    HAPPY = "happy"
    SAD = "sad"
    ANGRY = "angry"
    SUSPICIOUS = "suspicious"
    SURPRISED = "surprised"
    SLEEPY = "sleepy"
    LOVE = "love"
    GLITCH = "glitch"
    PREDATOR = "predator"
    CYN = "cyn"
    CYN_HAPPY = "cyn_happy"
    CYN_MAD = "cyn_mad"
    CYN_UWU = "cyn_uwu"
    CYN_GLITCH = "cyn_glitch"
    CYN_ANXIOUS = "cyn_anxious"
    CYN_CURIOUS = "cyn_curious"
    CYN_DETERMINED = "cyn_determined"
    CYN_SPEAKING = "cyn_speaking"


EXPRESSION_NAMES = tuple(item.value for item in Expression)

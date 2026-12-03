"""Frozen HKNP/HKCL conventional reference used by the paired RTK comparisons."""
import math

REFERENCE = "saas-rh70-niell-v1"
HEIGHTS = (350.67228, 7.7136)  # SatRef ellipsoidal heights, rover then base (m)
RH = 0.70


def zenith_wet(height):
    temp = 15.0 - 0.0065 * max(height, 0.0) + 273.16
    vapour = 6.108 * RH * math.exp((17.15 * temp - 4684.0) / (temp - 38.45))
    return 0.002277 * (1255.0 / temp + 0.05) * vapour


ZWD = tuple(zenith_wet(h) for h in HEIGHTS)

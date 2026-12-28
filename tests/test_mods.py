from __future__ import annotations

import pytest

from app.osu.mods import canonical, from_sig


def test_no_mods():
    mods = canonical(None)
    assert mods.sig == "NM"
    assert mods.display_str == "NM"
    assert mods.bitmask == 0
    assert mods.to_api() == 0


def test_string_order_and_display():
    mods = canonical("HDDT")
    assert mods.sig == "DT+HD"
    assert mods.acronyms == ("DT", "HD")
    assert mods.display_str == "HDDT"
    assert mods.bitmask == 64 + 8


def test_list_order_is_normalized():
    assert canonical(["HR", "HD"]).display_str == "HDHR"
    assert canonical(["HR", "HD"]).sig == "HD+HR"


def test_nc_is_dt_for_calculation_but_nc_for_display():
    mods = canonical([{"acronym": "NC"}])
    assert mods.sig == "DT"
    assert mods.display_str == "NC"
    assert mods.bitmask == 64
    assert "DT" in mods


def test_pf_is_sd():
    mods = canonical([{"acronym": "PF"}])
    assert mods.sig == "SD"
    assert mods.display_str == "PF"
    assert mods.bitmask == 32


def test_custom_rate_sig_and_payload():
    mods = canonical([{"acronym": "DT", "settings": {"speed_change": 1.35}}])
    assert mods.sig == "DT@1.35"
    assert mods.use_list is True
    assert mods.rate == pytest.approx(1.35)
    assert mods.to_api() == [{"acronym": "DT", "settings": {"speed_change": 1.35}}]


def test_default_rate_is_omitted_from_sig():
    mods = canonical([{"acronym": "DT", "settings": {"speed_change": 1.5}}])
    assert mods.sig == "DT"
    assert mods.rate == pytest.approx(1.5)


def test_from_sig_round_trip():
    mods = from_sig("HD+HR")
    assert mods.display_str == "HDHR"
    assert mods.sig == "HD+HR"
    assert mods.bitmask == 24

    custom = from_sig("DT@1.35")
    assert custom.sig == "DT@1.35"
    assert custom.rate == pytest.approx(1.35)


def test_unknown_mod_forces_list_payload():
    mods = canonical([{"acronym": "CL"}])
    assert mods.sig == "CL"
    assert mods.use_list is True
    assert mods.bitmask == 0
    assert isinstance(mods.to_api(), list)


def test_integer_bitmask():
    mods = canonical(8 + 64)
    assert mods.display_str == "HDDT"
    assert mods.sig == "DT+HD"

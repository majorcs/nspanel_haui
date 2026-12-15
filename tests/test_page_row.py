"""Row page rendering of slider and cover rows.

Pages are tested without HA: a bare ``RowPage`` records the Nextion commands
it sends, and items are minimal fakes exposing the HAUIItem accessors the
row page reads.
"""

import types

import pytest

from custom_components.nspanel_haui.haui.abstract.haui_item import HAUIItem
from custom_components.nspanel_haui.haui.features import CoverFeatures
from custom_components.nspanel_haui.haui.page.row import RowPage

_COLORS = {"component_active": 1, "text_disabled": 2}


class _Item:
    def __init__(self, item_type, state, attrs=None, config=None):
        self.item_type = item_type
        self.state = state
        self.attrs = attrs or {}
        self.config = config or {}
        self.stale = False

    supports = HAUIItem.supports
    get_reading_unit = HAUIItem.get_reading_unit

    def get(self, key, default=None):
        return self.config.get(key, default)

    def get_item_type(self):
        return self.item_type

    def get_item_state(self):
        return self.state

    def get_item_attr(self, attr, default=None):
        return self.attrs.get(attr, default)

    def translate_item_state(self):
        return f"translated:{self.state}"

    def is_stale(self, max_age):
        return self.stale

    def get_value(self):
        return self.config.get("value", self.state)


def _row_page():
    page = RowPage.__new__(RowPage)
    page.cmds = []
    page.send_cmd = page.cmds.append
    page.get_color = lambda key: _COLORS.get(key, 0)
    page.log = lambda *a, **kw: None
    # Sparse app for stale-data reads (threshold off → never stale).
    page.app = types.SimpleNamespace(
        device=types.SimpleNamespace(is_portrait=False, get=lambda key, default=0: default)
    )
    page._fnc_items = {}
    for name in [
        "r1_slider",
        "r1_slider_txt",
        "r1_btn_up",
        "r1_btn_stop",
        "r1_btn_down",
    ]:
        component = getattr(RowPage.COMPONENTS, name)
        page.set_function_component(component, component.name, name, row_index=0)
    return page


# --- slider rows ------------------------------------------------------------


@pytest.mark.parametrize(
    ("state", "step", "expected_max", "expected_val"),
    [
        # input_number reports float states even for integer steps
        ("21.0", 1, 15, 6),
        ("21", 1, 15, 6),
        ("21", 0.5, 150, 60),
        ("21.5", 0.5, 150, 65),
    ],
)
def test_slider_maps_state_to_scaled_value(state, step, expected_max, expected_val):
    page = _row_page()
    item = _Item("input_number", state, {"min": 15, "max": 30, "step": step})

    page.update_item_slider(item, 1)

    assert f"r1Slider.maxval={expected_max}" in page.cmds
    assert f"r1Slider.val={expected_val}" in page.cmds
    assert f'r1SliderTxt.txt="{state}"' in page.cmds


@pytest.mark.parametrize("state", ["unavailable", "unknown", None])
def test_slider_without_numeric_state_shows_state_text(state):
    page = _row_page()
    item = _Item("input_number", state, {"min": 15, "max": 30, "step": 1})

    page.update_item_slider(item, 1)

    assert "r1Slider.val=0" in page.cmds
    text_command = next(cmd for cmd in page.cmds if cmd.startswith("r1SliderTxt.txt="))
    assert text_command.endswith('.."')


def test_long_row_entity_name_is_shortened_to_fit_name_widget():
    page = _row_page()
    item = types.SimpleNamespace(
        get_name=lambda: "Kitchen ceiling recessed light",
        get_icon=lambda: "",
        get_color=lambda: 0,
    )
    calls = []
    page._active_items = {RowPage.COMPONENTS.r1_ovl: item}
    page.update_function_component = lambda name, **kwargs: calls.append((name, kwargs))
    page.get_item_display_type = lambda _item: "text"
    page.update_item_text = lambda _item, _idx: None

    page.update_row_entry(1)

    name = next(kwargs["text"] for component, kwargs in calls if component == "r1Name")
    assert name.endswith("..")
    assert len(name.encode()) <= 20


def test_long_row_value_is_shortened_to_fit_value_widget():
    page = _row_page()
    item = _Item("sensor", "A very long sensor value")

    assert page._value_cell_text(item).endswith("..")
    assert len(page._value_cell_text(item).encode()) <= 15


@pytest.mark.parametrize(
    ("state", "unit", "expected"),
    [
        ("576", "W", "576 W"),
        ("66.0", "%", "66.0%"),
        ("21.5", "°C", "21.5°C"),
        ("12", "µg/m³", "12 µg/m³"),
        ("on", None, "on"),
        # no number, nothing to measure
        ("unavailable", "W", "unavailable"),
        ("unknown", "W", "unknown"),
        # the display font has no euro sign
        ("0.31", "€/kWh", "0.31"),
        # too wide with its unit: the whole number wins
        ("123456789.12", "kWh", "123456789.12"),
    ],
)
def test_row_value_is_drawn_with_its_unit(state, unit, expected):
    item = _Item("sensor", state, {"unit_of_measurement": unit})

    assert _row_page()._value_cell_text(item) == expected


def test_row_value_template_formats_its_own_unit():
    item = _Item("sensor", "576", {"unit_of_measurement": "W"}, {"value": "0.58 kW"})

    assert _row_page()._value_cell_text(item) == "0.58 kW"


def test_stale_row_value_keeps_its_unit_before_the_mark():
    item = _Item("sensor", "576", {"unit_of_measurement": "W"})
    item.stale = True

    assert _row_page()._value_cell_text(item) == "576 W …"


@pytest.mark.parametrize("portrait", [False, True])
def test_row_values_line_up_on_the_right_in_landscape(portrait):
    page = _row_page()
    page.app.device.is_portrait = portrait
    page.set_title = lambda _title: None
    page.set_row_entries = lambda: None

    page.render_panel(types.SimpleNamespace(get_title=lambda: "Status"))

    expected = [] if portrait else [f"r{idx}BtnText.xcen=2" for idx in range(1, 6)]
    assert page.cmds == expected


# --- cover rows -------------------------------------------------------------

_ALL_COVER_FEATURES = CoverFeatures.OPEN | CoverFeatures.CLOSE | CoverFeatures.STOP


def _button_color(page, name):
    colors = [c for c in page.cmds if c.startswith(f"{name}.pco=")]
    return int(colors[-1].split("=")[1])


@pytest.mark.parametrize(
    ("state", "position", "stop_enabled"),
    [
        ("closed", 0, False),
        ("open", 100, False),
        ("opening", 40, True),
        ("closing", 40, True),
    ],
)
def test_cover_stop_enabled_only_while_moving(state, position, stop_enabled):
    page = _row_page()
    item = _Item(
        "cover",
        state,
        {"supported_features": _ALL_COVER_FEATURES, "current_position": position},
    )

    page.update_item_cover(item, 1)

    expected = _COLORS["component_active"] if stop_enabled else _COLORS["text_disabled"]
    assert _button_color(page, "r1BtnStop") == expected


@pytest.mark.parametrize(
    ("state", "attrs", "up", "down"),
    [
        # a garage door reports no position
        ("closed", {}, True, False),
        ("open", {}, False, True),
        ("opening", {}, True, True),
        ("closed", {"current_position": 0}, True, False),
        ("open", {"current_position": 40}, True, True),
        ("open", {"current_position": 100}, False, True),
        # a guessed state rules neither way out
        ("closed", {"assumed_state": True}, True, True),
    ],
)
def test_cover_offers_only_the_ways_it_can_still_move(state, attrs, up, down):
    page = _row_page()
    features = CoverFeatures.OPEN | CoverFeatures.CLOSE
    item = _Item("cover", state, {"supported_features": features, **attrs})

    page.update_item_cover(item, 1)

    for name, active in (("r1BtnUp", up), ("r1BtnDown", down)):
        color = _COLORS["component_active"] if active else _COLORS["text_disabled"]
        assert _button_color(page, name) == color
        assert f"tsw {name},{int(active)}" in page.cmds


def test_cover_with_missing_entity_renders_disabled_buttons():
    page = _row_page()
    item = _Item("cover", None)

    page.update_item_cover(item, 1)

    for name in ["r1BtnUp", "r1BtnStop", "r1BtnDown"]:
        assert _button_color(page, name) == _COLORS["text_disabled"]


@pytest.mark.parametrize("display_type", [None, "text", "toggle", "cover", "slider", "button"])
def test_showing_a_row_draws_its_entry_once(display_type):
    page = _row_page()
    item = object()
    drawn = []
    page._active_items = {RowPage.COMPONENTS.r1_ovl: item}
    page.update_function_component = lambda name, **kwargs: None
    page.get_item_display_type = lambda _item: display_type
    page.update_row_entry = drawn.append

    page.set_row_entry(1)

    assert drawn == [1]

"""Tests for the classic idle page: what it draws, where, and when.

The page runs its full ``set_panel`` lifecycle against a fake app that records
display commands and service calls, so assertions are on the ``xstr`` and
``fill`` commands that reach the display.
"""

from support.page_app import Entity, PageApp

from custom_components.nspanel_haui.haui.abstract.haui_panel import HAUIPanel
from custom_components.nspanel_haui.haui.page.classic import LAYOUTS, ClassicPage
from custom_components.nspanel_haui.haui.utils.draw_text import TRANSPARENT

WEATHER = "weather.home"
LANDSCAPE = LAYOUTS["landscape"]


def _forecast(*days):
    return {
        WEATHER: {
            "forecast": [
                {
                    "datetime": f"2026-12-{15 + i}T12:00:00+00:00",
                    "condition": condition,
                    "temperature": high,
                    "templow": low,
                }
                for i, (condition, high, low) in enumerate(days)
            ]
        }
    }


def _show(config=None, *, entities=None, forecast=None, portrait=False):
    app = PageApp(
        {
            WEATHER: Entity("sunny", {"temperature": 5.4, "temperature_unit": "°C"}),
            "sensor.inside": Entity(
                "21.5", {"unit_of_measurement": "°C", "device_class": "temperature"}
            ),
            **(entities or {}),
        },
        portrait=portrait,
    )
    app.responses["weather/get_forecasts"] = forecast or _forecast(
        ("rainy", 5, -1), ("sunny", 7, 0), ("cloudy", 3, -2), ("snowy", 1, -4)
    )
    panel = HAUIPanel(app, {"type": "classic", "item": WEATHER, **(config or {})})
    page = ClassicPage(app, {"page_id": 1})
    # navigation starts the page before it shows a panel
    page.started = True
    page.set_panel(panel)
    return app, page


def _at(app, rect):
    """The commands that drew into ``rect``."""
    prefix = f"xstr {rect.x},{rect.y},{rect.w},{rect.h},"
    return [c for c in app.cmds if c.startswith(prefix)]


def _text(command):
    return command.split(",", 10)[10].strip('"')


def test_the_clock_is_drawn_four_times_for_a_heavier_stroke():
    app, _page = _show()
    app.device.time = "07:05"

    clock = [c for c in app.cmds if c.endswith('"12:34"')]

    assert len(clock) == 4
    assert clock[0].startswith("xstr 0,32,450,112,5,")
    assert clock[0].split(",")[9] == "1"
    assert all(c.split(",")[9] == str(TRANSPARENT) for c in clock[1:])


def test_the_date_is_written_out_with_its_weekday():
    app, page = _show()
    page.get_locale = lambda: "hu_HU"
    app.timezone = "Europe/Budapest"
    app.cmds.clear()

    page.callback_update_hour({})

    (date,) = _at(app, LANDSCAPE.date)
    weekdays = ("hétfő", "kedd", "szerda", "csütörtök", "péntek", "szombat", "vasárnap")
    assert _text(date).endswith(weekdays)


def test_the_device_date_format_is_an_option():
    app, page = _show({"date_style": "device"})
    app.device.date = "15/12/2026"
    app.cmds.clear()

    page.callback_update_hour({})

    assert [_text(c) for c in _at(app, LANDSCAPE.date)] == ["15/12/2026"]


def test_the_weather_half_follows_the_clock_half():
    # A whole page in one burst would overrun the display's receive buffer.
    app, _page = _show()

    assert _at(app, LANDSCAPE.weather_temp) == []

    app.fire_timers()

    assert [_text(c) for c in _at(app, LANDSCAPE.weather_temp)] == ["5°C"]


def test_the_current_temperature_can_show_one_decimal():
    app, _page = _show({"temperature_decimal": True})
    app.fire_timers()

    assert [_text(c) for c in _at(app, LANDSCAPE.weather_temp)] == ["5.4°C"]
    # the forecast stays in whole degrees
    (first,) = _at(app, LANDSCAPE.days[0][2])
    assert _text(first) == "5° / -1°"


def test_a_temperature_just_below_zero_is_not_drawn_negative():
    app, _page = _show(
        {"temperature_decimal": True},
        entities={WEATHER: Entity("cloudy", {"temperature": -0.04, "temperature_unit": "°C"})},
    )
    app.fire_timers()

    assert [_text(c) for c in _at(app, LANDSCAPE.weather_temp)] == ["0.0°C"]


OUTSIDE = "sensor.terrace"


def _show_outside(state, config=None):
    return _show(
        {"outside_temp_item": OUTSIDE, **(config or {})},
        entities={
            OUTSIDE: Entity(state, {"unit_of_measurement": "°C", "device_class": "temperature"})
        },
    )


def test_an_outside_sensor_replaces_the_weather_temperature():
    app, _page = _show_outside("1.94", {"temperature_decimal": True})
    app.fire_timers()

    assert (OUTSIDE, None) in app.listeners
    assert [_text(c) for c in _at(app, LANDSCAPE.weather_temp)] == ["1.9°C"]
    # the icon still follows the weather entity
    assert _at(app, LANDSCAPE.weather_icon)


def test_a_change_of_the_outside_sensor_redraws_the_temperature():
    app, page = _show_outside("1.9")
    app.fire_timers()
    app.cmds.clear()

    app.get_item(OUTSIDE).state = "-3.2"
    page.callback_outside(OUTSIDE, "state", "1.9", "-3.2", {})

    assert [_text(c) for c in _at(app, LANDSCAPE.weather_temp)] == ["-3°C"]


def test_an_outside_sensor_without_a_value_shows_a_dash():
    app, _page = _show_outside("unavailable")
    app.fire_timers()

    assert [_text(c) for c in _at(app, LANDSCAPE.weather_temp)] == ["--°C"]


def test_four_forecast_columns_show_day_icon_and_high_low():
    app, _page = _show()
    app.fire_timers()

    names = [_text(c) for rect, _, _ in LANDSCAPE.days for c in _at(app, rect)]
    temps = [_text(c) for _, _, rect in LANDSCAPE.days for c in _at(app, rect)]
    icons = [_text(c) for _, rect, _ in LANDSCAPE.days for c in _at(app, rect)]

    assert names == ["Tue", "Wed", "Thu", "Fri"]
    assert temps == ["5° / -1°", "7° / 0°", "3° / -2°", "1° / -4°"]
    assert all(icons) and len(set(icons)) == 4


def test_a_short_forecast_leaves_the_other_columns_empty():
    app, page = _show(forecast=_forecast(("sunny", 7, 0)))
    app.fire_timers()
    app.cmds.clear()

    page.render_forecast()

    _name, _icon, temp = LANDSCAPE.days[1]
    assert [_text(c) for c in _at(app, temp)] == [""]


def test_a_forecast_answer_is_drawn_when_it_comes():
    app, page = _show()
    app.fire_timers()
    app.hold_off_worker = True
    app.cmds.clear()

    page.request_forecast()
    fn, args, on_done = app.off_worker.pop()
    app.responses["weather/get_forecasts"] = _forecast(("hail", 2, 1))
    on_done(fn(*args), None)

    (name, _icon, temp) = LANDSCAPE.days[0]
    assert [_text(c) for c in _at(app, temp)] == ["2° / 1°"]


def test_an_answer_to_an_older_request_is_dropped():
    app, page = _show()
    app.fire_timers()
    app.hold_off_worker = True
    page.request_forecast()
    old = app.off_worker.pop()
    page.request_forecast()
    app.cmds.clear()

    fn, args, on_done = old
    on_done(fn(*args), None)

    assert app.cmds == []


def test_the_top_corners_show_an_icon_and_a_value_each():
    app, _page = _show({"left_items": [{"item": "sensor.inside"}]})

    first = LANDSCAPE.entries[0]
    value_rect = first._replace(x=first.x + LANDSCAPE.entry_icon, w=first.w - LANDSCAPE.entry_icon)
    assert [_text(c) for c in _at(app, value_rect)] == ["21.5°C"]


def test_the_right_corner_fills_from_the_edge():
    app, _page = _show({"right_items": [{"item": "sensor.inside"}]})

    last = LANDSCAPE.entries[3]
    value_rect = last._replace(x=last.x + LANDSCAPE.entry_icon, w=last.w - LANDSCAPE.entry_icon)
    assert [_text(c) for c in _at(app, value_rect)] == ["21.5°C"]


def test_a_full_drawing_starts_from_a_plain_screen_and_skips_empty_places():
    app, _page = _show()

    assert app.cmds[0].startswith("fill 0,0,480,320,")
    assert not [c for c in app.cmds if c.endswith(',""')]


def test_a_redraw_clears_a_place_that_became_empty():
    app, page = _show({"left_items": [{"item": "sensor.inside"}]})
    app.entities["sensor.inside"].state = "unavailable"
    app.entities["sensor.inside"].attributes["hidden"] = True
    page._left_items = []
    app.cmds.clear()

    page.render_entries()

    first = LANDSCAPE.entries[0]
    value_rect = first._replace(x=first.x + LANDSCAPE.entry_icon, w=first.w - LANDSCAPE.entry_icon)
    assert [_text(c) for c in _at(app, value_rect)] == [""]


def test_the_minute_tick_redraws_only_the_clock():
    app, page = _show()
    app.fire_timers()
    app.cmds.clear()
    app.device.time = "12:35"

    for cb in app.ticks["minute"]:
        cb({})

    assert len(app.cmds) == 4
    assert all(c.endswith('"12:35"') for c in app.cmds)


def test_a_portrait_panel_uses_its_own_layout():
    app, _page = _show(portrait=True)

    assert app.cmds[0].startswith("fill 0,0,320,480,")
    assert _at(app, LAYOUTS["portrait"].time)


def test_the_page_stops_its_timer_and_ticks():
    app, page = _show()

    page.set_panel(None)

    assert app.timers == {}
    assert app.ticks["minute"] == []

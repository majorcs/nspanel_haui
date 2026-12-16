"""The classic idle screen: a big clock, the date, the weather now and for four days.

The layout of the nspanel-lovelace-ui screensaver, drawn on the blank page: no widget
of the TFT stands where these readings go, so every line is drawn with ``xstr``
(``haui/utils/draw_text.py``) into a rectangle of its own. Each rectangle is fixed and
painted whole, so a redraw replaces exactly what was there and a replay keeps one
command per rectangle.
"""

from __future__ import annotations

import zoneinfo
from datetime import datetime
from functools import partial
from typing import Any, NamedTuple

from ..abstract.component import Component, ComponentRegistry
from ..abstract.haui_event import HAUIEvent
from ..abstract.haui_item import HAUIItem
from ..abstract.haui_page import HAUIPage
from ..abstract.haui_panel import HAUIPanel
from ..mapping.descriptor import PageDescriptor, PageOption, _
from ..mapping.icon_mapping import WEATHER_MAPPING
from ..mapping.icons import ICO_MESSAGE
from ..utils.datetime import format_date, now
from ..utils.draw_text import (
    ALIGN_START,
    Rect,
    bold_xstr,
    fit,
    xstr,
)
from ..utils.icon import get_icon
from ..utils.locale_data import long_date_default
from ..utils.value import format_reading
from .clock_common import entry_option

FONT_SMALL = 0  # 20 px
FONT_TEXT = 1  # 24 px
FONT_LARGE = 2  # 32 px
FONT_ICON = 3  # 48 px
FONT_HUGE = 4  # 72 px
FONT_TIME = 5  # 96 px

NUM_DAYS = 4

#: Seconds between the two parts of a full drawing. Text in the big fonts takes the
#: display longer to draw than the commands behind it take to arrive, and a whole
#: page (about 1.3 KB) would overrun its 1 KB receive buffer; each part stays well
#: inside it and has this long to be drawn before the next arrives.
PART_DELAY = 0.3


class Layout(NamedTuple):
    """Where each reading goes, for one display model."""

    #: The four entry places of the top bar: two on the left, two on the right.
    entries: tuple[Rect, Rect, Rect, Rect]
    #: Width of an entry's icon; its value takes the rest of the place.
    entry_icon: int
    entry_font: int
    bell: Rect
    time: Rect
    date: Rect
    date_font: int
    line: Rect
    weather_icon: Rect
    weather_temp: Rect
    weather_temp_font: int
    #: One forecast column per day: its name, its icon, its high and low.
    days: tuple[tuple[Rect, Rect, Rect], ...]


def _days(x0: int, step: int, width: int, top: int) -> tuple[tuple[Rect, Rect, Rect], ...]:
    return tuple(
        (
            Rect(x0 + i * step, top, width, 28),
            Rect(x0 + i * step, top + 30, width, 52),
            Rect(x0 + i * step, top + 84, width, 30),
        )
        for i in range(NUM_DAYS)
    )


LAYOUTS: dict[str, Layout] = {
    # 450 px of the 480 show; the readings sit where the lovelace-ui screensaver had them.
    "landscape": Layout(
        entries=(
            Rect(4, 2, 96, 38),
            Rect(100, 2, 96, 38),
            Rect(254, 2, 96, 38),
            Rect(350, 2, 96, 38),
        ),
        entry_icon=28,
        entry_font=FONT_TEXT,
        bell=Rect(201, 2, 48, 38),
        time=Rect(0, 32, 450, 112),
        date=Rect(0, 146, 450, 40),
        date_font=FONT_LARGE,
        line=Rect(30, 192, 390, 2),
        weather_icon=Rect(4, 198, 112, 76),
        weather_temp=Rect(4, 276, 112, 40),
        weather_temp_font=FONT_LARGE,
        days=_days(120, 82, 80, 200),
    ),
    "portrait": Layout(
        # 320 px take four places side by side only in the small font; the bell goes
        # between the bar and the time.
        entries=(
            Rect(0, 2, 80, 36),
            Rect(80, 2, 80, 36),
            Rect(160, 2, 80, 36),
            Rect(240, 2, 80, 36),
        ),
        entry_icon=24,
        entry_font=FONT_SMALL,
        bell=Rect(140, 40, 40, 30),
        time=Rect(0, 66, 320, 112),
        date=Rect(0, 178, 320, 34),
        date_font=FONT_TEXT,
        line=Rect(20, 218, 280, 2),
        weather_icon=Rect(10, 226, 140, 80),
        weather_temp=Rect(150, 226, 160, 80),
        weather_temp_font=FONT_ICON,
        days=_days(0, 80, 80, 318),
    ),
}


class ClassicPage(HAUIPage):
    DESCRIPTOR = PageDescriptor(
        type_key="classic",
        page_name="blank",
        page_id=1,
        label=_("Classic"),
        description=_("Big clock, date and a four-day forecast, as on the original NSPanel UI."),
        category="backgrounds",
        options=[
            PageOption(
                key="item",
                kind="item",
                domain="weather",
                description=_("Weather entity for the current weather and the forecast."),
                section=_("Weather"),
            ),
            PageOption(
                key="weather_icons",
                kind="select",
                default="color",
                label=_("Weather icon color"),
                description=_(
                    "Use condition-based colors or monochrome (text color) for weather icons."
                ),
                choices=[("color", _("Color")), ("monochrome", _("Monochrome"))],
                section=_("Weather"),
            ),
            PageOption(
                key="outside_temp_item",
                kind="item",
                domain="sensor",
                label=_("Outside temperature sensor"),
                description=_(
                    "Sensor the outside temperature reads; empty reads the weather entity."
                ),
                section=_("Weather"),
            ),
            PageOption(
                key="temperature_decimal",
                kind="bool",
                default=False,
                label=_("Temperature with one decimal"),
                description=_(
                    "Current temperature to one decimal; the forecast stays in whole degrees."
                ),
                section=_("Weather"),
            ),
            PageOption(
                key="date_style",
                kind="select",
                default="long",
                label=_("Date"),
                description=_(
                    "The date with its weekday written out, or in the device's date format."
                ),
                choices=[("long", _("With weekday")), ("device", _("Device date format"))],
                section=_("Appearance"),
            ),
            entry_option(
                "left_items",
                _("Top left"),
                _("Up to 2 entries in the top left corner, each an icon and a value."),
            ),
            entry_option(
                "right_items",
                _("Top right"),
                _("Up to 2 entries in the top right corner, each an icon and a value."),
            ),
            PageOption(
                key="show_notifications",
                kind="bool",
                default=True,
                label=_("Show notifications"),
                description=_("Show a bell at the top while notifications wait; a tap opens them."),
                section=_("Notifications"),
            ),
        ],
        icon="mdi:clock-digital",
        has_header=False,
    )

    # Not merged from HAUIPage: the blank page has no header buttons.
    COMPONENTS = ComponentRegistry(
        h_blank=Component(1, "hBlank"),
    )

    # panel

    def prepare(self) -> None:
        self._weather_item: HAUIItem | None = None
        # a measured outside temperature, shown instead of the weather entity's
        self._outside_item: HAUIItem | None = None
        self._left_items: list[HAUIItem] = []
        self._right_items: list[HAUIItem] = []
        self._weather_icons_mode = "color"
        self._temperature_decimals = 0
        self._date_style = "long"
        self._show_notifications = True
        # token of the forecast request whose answer may draw
        self._forecast_request: object | None = None
        self._forecast: list[dict[str, Any]] | None = None
        # while a full drawing runs, the screen behind it is plain background, so an
        # empty reading needs no command
        self._blank = False
        # the timer that draws the weather half of a full drawing
        self._weather_part: str | None = None

    def start_panel(self, panel: HAUIPanel) -> None:
        self.app.subscribe_tick("minute", self.callback_update_time)
        self.app.subscribe_tick("hour", self.callback_update_hour)
        self._weather_icons_mode = self.option(panel, "weather_icons")
        self._temperature_decimals = 1 if self.option(panel, "temperature_decimal") else 0
        self._date_style = self.option(panel, "date_style")
        self._show_notifications = self.option(panel, "show_notifications")
        weather_id = self._extract_entity_id(self.option(panel, "item"))
        if weather_id:
            self._weather_item = self._make_item({"item": weather_id})
            self.add_item_listener(weather_id, self.callback_weather, attribute="all")
        outside_id = self._extract_entity_id(self.option(panel, "outside_temp_item"))
        if outside_id:
            self._outside_item = self._make_item({"item": outside_id})
            self.add_item_listener(outside_id, self.callback_outside)
        self._left_items = self._build_items_from_panel(panel, "left_items")
        self._right_items = self._build_items_from_panel(panel, "right_items")
        self.listen_items([*self._left_items, *self._right_items], self.render_entries)
        self.on_release(self.COMPONENTS.h_blank, self.callback_touch)
        if self._show_notifications:
            self.app.controller["notification"].set_blinker_callback(self.render_bell)

    def render_panel(self, panel: HAUIPanel) -> None:
        """Draw the page whole: the clock half now, the weather half a moment later."""
        layout = self.layout
        self._cancel_timer("_weather_part")
        self._blank = True
        try:
            # The blank page may already show another panel of this page, so the
            # drawing starts from a plain screen.
            width, height = (320, 480) if self.app.device.is_portrait else (480, 320)
            self.send_cmd(f"fill 0,0,{width},{height},{self.get_color('background')}")
            self.render_time()
            self.render_date()
            x, y, w, h = layout.line
            self.send_cmd(f"fill {x},{y},{w},{h},{self.get_color('text_inactive')}")
            self.render_entries()
            self.render_bell()
        finally:
            self._blank = False
        self._weather_part = self.app.run_in(self._render_weather_part, PART_DELAY)
        self.request_forecast()

    def _render_weather_part(self, _kwargs: Any = None) -> None:
        self._weather_part = None
        if not self.started:
            return
        self._blank = True
        try:
            with self.rec_cmd:
                self.render_weather()
                self.render_forecast()
        finally:
            self._blank = False

    def _stop_panel(self, panel: HAUIPanel) -> None:
        # drop a forecast still on its way, and the weather half not drawn yet
        self._forecast_request = None
        self._cancel_timer("_weather_part")
        self.app.unsubscribe_tick("minute", self.callback_update_time)
        self.app.unsubscribe_tick("hour", self.callback_update_hour)
        self.app.controller["notification"].clear_blinker_callback()

    # drawing

    @property
    def layout(self) -> Layout:
        return LAYOUTS["portrait" if self.app.device.is_portrait else "landscape"]

    def _text(self, rect: Rect, text: str, font: int, color: int | None = None, **kw: Any) -> None:
        """Paint *rect* in the background and draw *text* in it, cut to fit."""
        if self._blank and not text:
            return
        self.send_cmd(
            xstr(
                rect,
                fit(text, font, rect),
                font,
                self.get_color("text") if color is None else color,
                self.get_color("background"),
                **kw,
            )
        )

    def render_time(self) -> None:
        rect = self.layout.time
        text = fit(self.app.device.format_time(), FONT_TIME, rect)
        # one by one, so the batch a render records keeps them in their place
        for command in bold_xstr(
            rect, text, FONT_TIME, self.get_color("text"), self.get_color("background")
        ):
            self.send_cmd(command)

    def render_date(self) -> None:
        if self._date_style == "device":
            text = self.app.device.format_date()
        else:
            locale = self.get_locale()
            text = format_date(now(self.app.get_timezone()), long_date_default(locale), locale)
        self._text(self.layout.date, text, self.layout.date_font)

    def render_entries(self) -> None:
        """Draw the top bar's entries: an icon in the entry's colour, then its value."""
        layout = self.layout
        # The left places fill from the left corner, the right ones from the right.
        left = [*self._left_items, None, None][:2]
        right = [None, None, *self._right_items][-2:]
        for rect, item in zip(layout.entries, [*left, *right], strict=True):
            icon_rect = Rect(rect.x, rect.y, layout.entry_icon, rect.h)
            value_rect = Rect(
                rect.x + layout.entry_icon, rect.y, rect.w - layout.entry_icon, rect.h
            )
            if item is None or item.is_skip():
                icon = value = ""
                color = None
            else:
                icon = item.get_icon()
                value = format_reading(item.get_value(), item.get_reading_unit())
                color = item.get_color(variant=self.theme.background_variant())
            self._text(icon_rect, icon, layout.entry_font, color)
            self._text(value_rect, value, layout.entry_font, xcen=ALIGN_START)

    def render_bell(self) -> None:
        """The notification bell: blinking while new ones wait, steady while any are queued."""
        notification = self.app.controller["notification"]
        color = self.get_color("component_text")
        show = False
        if self._show_notifications:
            if notification.blinker.new_notifications:
                show = datetime.now().second % 2 == 0
                color = self.get_color("component_accent")
            else:
                show = notification.has_notifications()
        with self.rec_cmd:
            self._text(self.layout.bell, ICO_MESSAGE if show else "", FONT_TEXT, color)

    def render_weather(self) -> None:
        """The weather now: its icon and the temperature."""
        layout = self.layout
        icon = temp = ""
        color = None
        if self._weather_item is not None:
            icon = self._weather_item.get_icon()
            temp = self._temperature(
                self._weather_item.get_item_attr("temperature"), self._temperature_decimals
            )
            if temp:
                temp += self._weather_item.get_item_attr("temperature_unit", "°C").lstrip("°")
            if self._weather_icons_mode != "monochrome":
                color = self._weather_item.get_color(variant=self.theme.background_variant())
        if self._outside_item is not None:
            # The sensor's own reading replaces the weather entity's; while it has
            # none, a dash says so rather than showing the forecast's value.
            unit = self._outside_item.get_item_attr("unit_of_measurement", "°C").lstrip("°")
            temp = self._temperature(
                self._outside_item.get_item_state(), self._temperature_decimals
            )
            temp = f"{temp}{unit}" if temp else f"--°{unit}"
        self._text(layout.weather_icon, icon, FONT_HUGE, color)
        self._text(layout.weather_temp, temp, layout.weather_temp_font)

    def render_forecast(self) -> None:
        """The forecast columns, from the last forecast the weather entity gave."""
        forecast = self._forecast or []
        for index, (name_rect, icon_rect, temp_rect) in enumerate(self.layout.days):
            day = forecast[index] if index < len(forecast) else None
            name = icon = temps = ""
            color = None
            if day is not None:
                name = self._day_name(day)
                condition = day.get("condition", "")
                icon = get_icon(WEATHER_MAPPING.get(condition, "")) or ""
                color = self._condition_color(condition)
                high = self._temperature(day.get("temperature"))
                low = self._temperature(day.get("templow"))
                temps = f"{high} / {low}" if high and low else high or low
            self._text(name_rect, name, FONT_TEXT)
            self._text(icon_rect, icon, FONT_ICON, color)
            self._text(temp_rect, temps, FONT_SMALL)

    def _temperature(self, value: Any, decimals: int = 0) -> str:
        """A temperature rounded to *decimals*, ``°`` without the unit; the forecast uses 0."""
        try:
            # "z" turns a rounded -0.0 into 0.0
            return f"{float(value):z.{decimals}f}°"
        except TypeError, ValueError:
            return ""

    def _day_name(self, day: dict[str, Any]) -> str:
        # Home Assistant gives forecast times in ISO 8601.
        when = datetime.fromisoformat(str(day["datetime"]))
        if when.tzinfo is not None:
            # A forecast time is shown in Home Assistant's time zone, like every
            # other timestamp the panels draw.
            when = when.astimezone(zoneinfo.ZoneInfo(self.app.get_timezone()))
        return format_date(when, "%a", self.get_locale())

    def _condition_color(self, condition: str) -> int | None:
        if self._weather_icons_mode == "monochrome":
            return None
        variant = self.theme.background_variant()
        color = self.get_icon_color("weather", condition.replace("-", "_"), variant)
        if color is None:
            color = self.get_icon_color("weather", "default", variant)
        return color

    # forecast

    def request_forecast(self) -> None:
        """Ask the weather entity for its daily forecast; only the newest answer draws."""
        if self._weather_item is None:
            return
        weather_id = self._weather_item.get_item_id()
        # A weather integration may answer get_forecasts from the network, so the call
        # runs off the worker.
        self._forecast_request = request = object()
        self.app.submit_off_worker(
            partial(
                self.app.call_service,
                "weather/get_forecasts",
                return_response=True,
                target={"entity_id": weather_id},
                service_data={"type": "daily"},
            ),
            on_done=partial(self._apply_forecast, request, weather_id),
        )

    def _apply_forecast(
        self, request: object, weather_id: str, result: Any, error: BaseException | None
    ) -> None:
        if request is not self._forecast_request:
            return
        if error is not None:
            self.log("Weather forecast service call failed", level="WARNING", exc_info=error)
            return
        try:
            forecast = result["result"]["response"][weather_id]["forecast"]
        except (KeyError, IndexError, TypeError) as exc:
            # A failed update keeps the forecast on the display.
            self.log(f"Weather forecast extract failed: {exc}", level="WARNING")
            return
        self._forecast = list(forecast or [])
        if self._weather_part is not None:
            # the weather half of the drawing still to come draws it
            return
        with self.rec_cmd:
            self.render_forecast()

    # callback

    def callback_update_time(self, cb_args: Any) -> None:
        if not self.started:
            return
        with self.rec_cmd:
            self.render_time()

    def callback_update_hour(self, cb_args: Any) -> None:
        """The date turns over at midnight, and a forecast is worth asking for again."""
        if not self.started:
            return
        with self.rec_cmd:
            self.render_date()
        self.request_forecast()

    def callback_weather(
        self, item: str, attribute: str, old: Any, new: Any, kwargs: dict[str, Any]
    ) -> None:
        if self._weather_part is None:
            with self.rec_cmd:
                self.render_weather()
        self.request_forecast()

    def callback_outside(
        self, item: str, attribute: str, old: Any, new: Any, kwargs: dict[str, Any]
    ) -> None:
        if self._weather_part is None:
            with self.rec_cmd:
                self.render_weather()

    def callback_touch(self, event: HAUIEvent, component: Component) -> None:
        notification = self.app.controller["notification"]
        if self._show_notifications and notification.has_notifications():
            notification.open_notifications()

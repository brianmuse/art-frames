"""A TV that comes on by itself after Sleep After turned it off, and the motion sensitivity for the night.

A Frame's own motion sensor can turn the screen on again. With no one there, the blank and the short Sleep
After stay, so the TV turns itself off again. With the short Sleep After, the TV's motion sensitivity goes to
its lowest level. Every TV here is a fake (DemoTelevision subclasses): no test contacts a TV or a sensor.
"""
# ruff: noqa: F811

import logging

import pytest
from test_away_off import OFF, empty_until_blank, keys, room, sleep_set, sleeps, turned_off  # noqa: F401  (room is a fixture)
from test_presence_power import HOUR, PowerTV, at, blanked, control, samsung, tv  # noqa: F401  (tv is a fixture)
from test_sensors import rig  # noqa: F401  (a fixture)

from art_frames import sensor_control
from art_frames.television import DisplayError

LINE = "the TV came on by itself"
DARK = 0.5


def levels(rig):
    """The motion sensitivity levels Art Frames set, in order."""
    return [value for name, value in rig["calls"] if name == "motion_sensitivity"]


def saved(rig):
    return (rig["screen"].library.state(sensor_control.SAMSUNG) or {}).get("saved") or {}


def undone(rig):
    return ("undo-blank", None) in rig["calls"]


class StubbornTV(PowerTV):
    """A PowerTV whose motion sensitivity change fails with display["motion_error"]."""

    def set_option(self, field, value):
        if field == "motion_sensitivity" and self.display.get("motion_error"):
            self.calls.append((field, value))
            raise DisplayError(self.display["motion_error"])
        return super().set_option(field, value)


# The TV came on by itself.


@pytest.mark.parametrize("presence, who", [(False, "nobody there"), (None, "no presence reading")])
def test_a_tv_that_comes_on_by_itself_keeps_the_blank_and_the_short_sleep_after(room, caplog, presence, who):
    turned_off(room)
    room["display"]["power"] = "on"  # the TV's own motion sensor: no wake from Art Frames
    with caplog.at_level(logging.INFO):
        assert at(room, 60 + 50 * 60, presence) == "blanked"
        for seconds in (5, 10, 60, 240):
            assert at(room, 60 + 50 * 60 + seconds, presence) == "blanked"
    assert caplog.text.count(LINE) == 1  # one line for one self-wake
    assert f"TV main: {LINE} ({who}); blank kept, Sleep After stays 5 min" in caplog.text
    assert "away steps start again" not in caplog.text and "Sleep After off" not in caplog.text
    assert blanked(room) and not undone(room)
    assert sleeps(room) == ["5"] and room["display"]["motion_timer"] == "5"  # nothing sent again
    state = control(room)
    assert state["tv_off"] is False and state["night"] == "5" and state["blanked"] is True
    assert keys(room) == [] and ("wake", None) not in room["calls"]


def test_each_self_wake_logs_once_and_the_next_standby_is_art_frames_own_off_again(room, caplog):
    turned_off(room)
    with caplog.at_level(logging.INFO):
        for minute in (50, 57, 64):
            room["display"]["power"] = "on"
            assert at(room, 60 + minute * 60, False) == "blanked"
            room["display"]["power"] = "standby"
            assert at(room, 60 + (minute + 6) * 60, False, **OFF) == "standby"
            assert control(room)["tv_off"] is True
    assert caplog.text.count(LINE) == 3
    assert sleeps(room) == ["5"] and blanked(room) and not undone(room)


def test_someone_there_after_a_self_wake_gets_the_screen_back(room):
    turned_off(room)
    room["display"]["power"] = "on"
    assert at(room, 60 + 50 * 60, False) == "blanked"
    assert at(room, 60 + 51 * 60, True) == "day"  # someone is there: Sleep After off
    assert at(room, 60 + 51 * 60 + 5, True) == "back" and not blanked(room)
    assert room["display"]["motion_timer"] == "off"


def test_a_tv_on_with_someone_there_behaves_as_before(room, caplog):
    turned_off(room)
    room["display"]["power"] = "on"  # the remote, with someone in the room
    with caplog.at_level(logging.INFO):
        assert at(room, 60 + 50 * 60, True) == "day"
        assert at(room, 60 + 50 * 60 + 5, True) == "back"
    assert LINE not in caplog.text and "someone is back" in caplog.text
    assert not blanked(room) and sleeps(room) == ["5", "off"]


def test_a_tv_that_wakes_into_tv_mode_is_no_self_wake(room, caplog):
    turned_off(room)
    with caplog.at_level(logging.INFO):
        assert at(room, 60 + 40 * 60, False, playing=True) == "watching"
        room["display"]["power"] = "on"
        assert at(room, 60 + 50 * 60, False) == "day"
        assert at(room, 60 + 50 * 60 + 5, False) == "restart"
    assert LINE not in caplog.text and not blanked(room)


def test_turn_on_now_is_no_self_wake(room, caplog):
    turned_off(room)
    room["display"]["power"] = "on"
    room["screen"].controller._asked_on(room["screen"].configs.load())  # what Turn on now and Screen on call
    assert control(room)["asked_on"] is True
    with caplog.at_level(logging.INFO):
        assert at(room, 60 + 50 * 60, False) == "day"
        assert at(room, 60 + 50 * 60 + 5, False) == "restart"
    assert LINE not in caplog.text and not blanked(room)
    assert control(room)["asked_on"] is False


def test_asked_on_is_not_stored_without_sensor_control(room):
    def off(raw):
        raw["sensor"]["enabled"] = False
    room["screen"].configs.mutate(off)
    room["screen"].controller._asked_on(room["screen"].configs.load())
    assert not control(room).get("asked_on")


def test_a_tv_someone_turned_off_and_on_still_gets_the_full_time(room):
    # No short Sleep After from Art Frames (the TV went to standby another way): not a self-wake.
    empty_until_blank(room)
    room["display"]["power"] = "standby"
    assert at(room, 60 + 20 * 60, False, **OFF) == "standby"
    room["display"]["power"] = "on"
    assert at(room, 60 + HOUR, False) == "blanked" and sleeps(room) == []
    assert room["memory"].self_woke is False


def test_a_self_wake_inside_the_hours_keeps_the_nights_sleep_after(tv, caplog, monkeypatch):
    # Sleep After was set after the hours (23:00). The TV comes on by itself at 07:30, inside the hours.
    tv["enable"](blank_after=5)
    at(tv, 0, True)
    empty_until_blank(tv)
    tv["display"]["power"] = "standby"  # the TV went to standby another way, before the off step
    assert at(tv, 60 + 20 * 60, False, **OFF) == "standby"
    tv["display"]["power"] = "on"
    assert at(tv, 15 * HOUR, False) == "night"  # 23:00, the TV on again
    tv["display"]["power"] = "standby"
    assert at(tv, 15 * HOUR + 6 * 60, False, **OFF) == "standby"
    tv["display"]["power"] = "on"
    with caplog.at_level(logging.INFO):
        assert at(tv, 23 * HOUR + 30 * 60, False) == "blanked"  # 07:30
        assert at(tv, 23 * HOUR + 31 * 60, False) == "blanked"
    assert caplog.text.count(LINE) == 1
    assert sleeps(tv) == ["5"] and blanked(tv)
    assert control(tv)["empty_sleep"] is True  # the off step's Sleep After from here on
    # The next standby is Art Frames' own off.
    tv["display"]["power"] = "standby"
    assert at(tv, 23 * HOUR + 36 * 60, False, **OFF) == "standby"
    assert control(tv)["tv_off"] is True
    # A scheduled wake comes near while the TV is on again: Sleep After goes off first.
    tv["display"]["power"] = "on"
    assert at(tv, 23 * HOUR + 40 * 60, False) == "blanked"
    monkeypatch.setattr(tv["screen"].controller, "_wake_window", lambda cfg, now: (True, now, False))
    assert at(tv, 23 * HOUR + 41 * 60, False) == "day"
    assert sleeps(tv) == ["5", "off"] and control(tv)["empty_sleep"] is False


def test_a_self_wake_in_a_dark_room_logs_and_changes_nothing(tv, caplog):
    tv["enable"](dark_below=2.0, blank_after=5)
    at(tv, 0, True)
    for seconds in range(15, 181, 15):  # the lights go off, someone stays (asleep)
        at(tv, seconds, True, lux=DARK)
    assert blanked(tv) and control(tv)["night"] == "5"
    tv["display"]["power"] = "standby"
    assert at(tv, 10 * 60, True, lux=DARK, **OFF) == "standby"
    assert control(tv)["tv_off"] is True
    del tv["calls"][:]
    tv["display"]["power"] = "on"
    with caplog.at_level(logging.INFO):
        for seconds in (0, 5, 60):
            assert at(tv, 20 * 60 + seconds, True, lux=DARK) == "blanked"
    assert caplog.text.count(LINE) == 1
    assert f"{LINE} (room dark, someone there); blank kept, Sleep After stays 5 min" in caplog.text
    assert blanked(tv) and tv["calls"] == []  # nothing is sent to the TV


# Motion sensitivity with the short Sleep After.


def test_the_off_step_sets_the_lowest_motion_sensitivity_and_saves_the_owners(room, caplog):
    room["display"]["motion_sensitivity"] = 3
    with caplog.at_level(logging.INFO):
        sleep_set(room)
    assert levels(room) == [1] and room["display"]["motion_sensitivity"] == 1
    assert saved(room) == {"motion_timer": "15", "motion_sensitivity": 3}
    assert "TV main: motion sensitivity 1 (the lowest, while Sleep After is set)" in caplog.text
    for seconds in (5, 60, 120):  # nothing is sent again
        at(room, 60 + 30 * 60 + seconds, False)
    assert levels(room) == [1] and sleeps(room) == ["5"]


def test_the_night_sets_it_and_the_day_puts_the_owners_level_back(tv, caplog):
    at(tv, 15 * HOUR - 120, False)
    assert at(tv, 15 * HOUR, False) == "night"
    assert tv["display"]["motion_sensitivity"] == 1 and saved(tv)["motion_sensitivity"] == 2
    with caplog.at_level(logging.INFO):
        assert at(tv, 23 * HOUR, False) == "day"  # 07:00 the next day
    assert tv["display"]["motion_sensitivity"] == 2 and levels(tv) == [1, 2]
    assert "motion_sensitivity" not in saved(tv)  # the next night saves the level the TV has then
    assert "TV main: motion sensitivity 2 (the level from before)" in caplog.text


def test_someone_back_puts_the_owners_level_back(room):
    sleep_set(room)
    assert at(room, 60 + 32 * 60, True) == "day"
    assert room["display"]["motion_sensitivity"] == 2 and levels(room) == [1, 2]


def test_a_level_already_at_the_lowest_is_not_sent(room):
    room["display"]["motion_sensitivity"] = 1
    sleep_set(room)
    assert levels(room) == []
    assert at(room, 60 + 32 * 60, True) == "day" and levels(room) == []
    assert room["display"]["motion_sensitivity"] == 1


def test_a_tv_without_the_setting_is_left_alone(room, monkeypatch):
    real = PowerTV.display_settings

    def without(self):
        return {**real(self), "motion_sensitivity": None}
    monkeypatch.setattr(PowerTV, "display_settings", without)
    sleep_set(room)
    assert levels(room) == [] and saved(room) == {"motion_timer": "15"}
    assert control(room)["night"] == "5"


def test_a_tv_that_refuses_the_level_still_gets_sleep_after(room, caplog):
    room["screen"].controller.tv_factory = lambda cfg: StubbornTV(room["display"], room["calls"])
    room["display"]["motion_error"] = "rejected"
    with caplog.at_level(logging.INFO):
        sleep_set(room)
    assert control(room)["night"] == "5" and levels(room) == [1]
    assert saved(room) == {"motion_timer": "15"}  # refused: not Art Frames' to restore
    assert "TV main: motion sensitivity not changed (rejected); Art Frames leaves it as it is" in caplog.text
    at(room, 60 + 36 * 60, False)
    assert levels(room) == [1]  # no endless tries


def test_a_failed_level_never_holds_back_sleep_after(room, caplog):
    room["screen"].controller.tv_factory = lambda cfg: StubbornTV(room["display"], room["calls"])
    room["display"]["motion_error"] = "not-art-mode"
    empty_until_blank(room)
    start = 60 + 30 * 60
    with caplog.at_level(logging.INFO):
        assert at(room, start, False) == "tv_off"  # Sleep After is set and recorded at once
        state = control(room)
        assert room["display"]["motion_timer"] == "5" and state["night"] == "5" and state["empty_sleep"] is True
        assert at(room, start + 60, False) == "blanked" and levels(room) == [1]  # waits SAMSUNG_RETRY
        assert at(room, start + 5 * 60, False) == "motion"
        assert at(room, start + 10 * 60, False) == "motion"  # the third failure ends the tries
        assert at(room, start + 15 * 60, False) == "blanked"
    assert levels(room) == [1, 1, 1] and sleeps(room) == ["5"]
    assert caplog.text.count("motion sensitivity not changed (not-art-mode); Art Frames tries again in 5 min") == 1
    assert "motion sensitivity not changed (not-art-mode); Art Frames leaves it as it is" in caplog.text
    assert "Sleep After not changed" not in caplog.text


def test_a_second_try_that_works_sets_the_level(room):
    room["screen"].controller.tv_factory = lambda cfg: StubbornTV(room["display"], room["calls"])
    room["display"]["motion_error"] = "failed"
    empty_until_blank(room)
    start = 60 + 30 * 60
    assert at(room, start, False) == "tv_off"
    room["display"]["motion_error"] = None
    assert at(room, start + 5 * 60, False) == "motion"
    assert room["display"]["motion_sensitivity"] == 1 and sleeps(room) == ["5"]
    assert at(room, start + 10 * 60, False) == "blanked" and levels(room) == [1, 1]


def test_someone_in_after_a_failed_level_still_turns_sleep_after_off(room):
    # The motion sensitivity change failed, but Art Frames knows it set Sleep After: someone there turns it off.
    room["screen"].controller.tv_factory = lambda cfg: StubbornTV(room["display"], room["calls"])
    room["display"]["motion_error"] = "failed"
    sleep_set(room)
    assert at(room, 60 + 32 * 60, True) == "day"
    assert room["display"]["motion_timer"] == "off" and control(room)["night"] is None
    assert room["display"].get("motion_sensitivity", 2) == 2 and "motion_sensitivity" not in saved(room)


def test_standby_after_a_failed_level_is_still_art_frames_own_off(room):
    room["screen"].controller.tv_factory = lambda cfg: StubbornTV(room["display"], room["calls"])
    room["display"]["motion_error"] = "not-confirmed"
    turned_off(room)  # asserts tv_off


def test_a_failed_restore_keeps_the_night_working_and_is_tried_again(tv):
    tv["screen"].controller.tv_factory = lambda cfg: StubbornTV(tv["display"], tv["calls"])
    at(tv, 15 * HOUR - 120, False)
    assert at(tv, 15 * HOUR, False) == "night" and tv["display"]["motion_sensitivity"] == 1
    tv["display"]["motion_error"] = "failed"
    assert at(tv, 15 * HOUR + 60, True) == "day"  # someone there: Sleep After off; the level stays for now
    assert tv["display"]["motion_timer"] == "off" and control(tv)["night"] is None
    assert tv["display"]["motion_sensitivity"] == 1 and saved(tv)["motion_sensitivity"] == 2
    # The room empties: the short Sleep After is set again.
    assert at(tv, 15 * HOUR + 120, False) != "night"
    assert at(tv, 15 * HOUR + 240, False) == "night"
    assert tv["display"]["motion_timer"] == "5" and saved(tv)["motion_sensitivity"] == 2
    # Someone there again, and the TV takes the level now: the owner's level is back.
    tv["display"]["motion_error"] = None
    assert at(tv, 15 * HOUR + 600, True) == "day"
    assert tv["display"]["motion_sensitivity"] == 2 and "motion_sensitivity" not in saved(tv)


def test_a_failed_restore_is_tried_again_while_sleep_after_stays_off(tv):
    tv["screen"].controller.tv_factory = lambda cfg: StubbornTV(tv["display"], tv["calls"])
    at(tv, 15 * HOUR - 120, False)
    assert at(tv, 15 * HOUR, False) == "night"
    tv["display"]["motion_error"] = "failed"
    assert at(tv, 15 * HOUR + 60, True) == "day"
    for minutes in (6, 11, 16, 21):  # more failures than MAX_SAMSUNG_TRIES: the owner's level is never given up
        assert at(tv, 15 * HOUR + 60 * minutes, True) == "motion"
    assert tv["display"]["motion_sensitivity"] == 1 and saved(tv)["motion_sensitivity"] == 2
    tv["memory"].__dict__.update(sensor_control.Memory().__dict__)  # a restart of Art Frames in between
    tv["display"]["motion_error"] = None
    assert at(tv, 15 * HOUR + 60 * 22, True) == "motion"
    assert tv["display"]["motion_sensitivity"] == 2 and "motion_sensitivity" not in saved(tv)
    assert at(tv, 15 * HOUR + 60 * 28, True) != "motion"


def test_turn_on_now_after_a_self_wake_brings_the_image_back(room):
    turned_off(room)
    room["display"]["power"] = "on"
    assert at(room, 60 + 50 * 60, False) == "blanked" and room["memory"].self_woke
    room["screen"].controller._asked_on(room["screen"].configs.load())
    assert at(room, 60 + 51 * 60, False) == "day"
    assert room["display"]["motion_timer"] == "off"
    assert at(room, 60 + 51 * 60 + 5, False) == "restart" and not blanked(room)
    assert at(room, 60 + 51 * 60 + 10, False) == "away"  # the steps count again from now


def test_art_frames_own_wake_is_no_self_wake_when_the_person_has_left(room, caplog):
    turned_off(room)
    assert at(room, 60 + 40 * 60, True, **OFF) == "woke"
    with caplog.at_level(logging.INFO):
        assert at(room, 60 + 40 * 60 + 5, False) == "day"  # they walked past: still Art Frames' own screen-on
        assert at(room, 60 + 40 * 60 + 10, False) == "restart"
    assert LINE not in caplog.text and not blanked(room)


def test_a_wake_from_before_the_off_does_not_hide_a_self_wake(room, caplog):
    sleep_set(room)
    sensor_control.merge(room["screen"].library, sensor_control.CONTROL, wake_at=1.0, wake_result="confirmed")
    room["display"]["power"] = "standby"
    assert at(room, 60 + 36 * 60, False, **OFF) == "standby"
    room["display"]["power"] = "on"
    with caplog.at_level(logging.INFO):
        assert at(room, 60 + 50 * 60, False) == "blanked"
    assert LINE in caplog.text


def test_control_on_again_before_the_restore_puts_the_level_back(room):
    room["display"]["motion_sensitivity"] = 3
    sleep_set(room)

    def switch(on):
        def change(raw):
            raw["sensor"]["enabled"] = on
        room["screen"].configs.mutate(change)
    switch(False)
    room["clock"].now += 5
    room["status"]()
    assert room["run"]() == "off"  # a restore waits
    switch(True)
    sensor_control.request_samsung(room["screen"].library, "off")  # what turning control on asks for
    room["clock"].now += HOUR
    room["status"]()
    assert samsung(room) == "done" and room["display"]["motion_timer"] == "off"
    assert at(room, 2 * HOUR, True) == "motion"  # the control pass puts the level back
    assert room["display"]["motion_sensitivity"] == 3 and "motion_sensitivity" not in saved(room)


def test_a_level_that_cannot_be_put_back_never_holds_up_control(room):
    room["screen"].controller.tv_factory = lambda cfg: StubbornTV(room["display"], room["calls"])
    sleep_set(room)

    def switch(on):
        def change(raw):
            raw["sensor"]["enabled"] = on
        room["screen"].configs.mutate(change)
    switch(False)
    room["clock"].now += 5
    room["status"]()
    assert room["run"]() == "off"
    switch(True)
    sensor_control.request_samsung(room["screen"].library, "off")
    room["display"]["motion_error"] = "failed"
    room["clock"].now += HOUR
    room["status"]()
    assert samsung(room) == "done"  # the "off" request ends: control runs
    assert room["screen"].library.state(sensor_control.SAMSUNG)["want"] is None
    assert at(room, 2 * HOUR, True) == "motion" and saved(room)["motion_sensitivity"] == 2  # still tried
    assert at(room, 2 * HOUR + 5, True) != "samsung"


def night_then_failed_restore(tv):
    """The night set level 1 (the owner's is 2); someone is there, and the restore fails once."""
    tv["screen"].controller.tv_factory = lambda cfg: StubbornTV(tv["display"], tv["calls"])
    at(tv, 15 * HOUR - 120, False)
    assert at(tv, 15 * HOUR, False) == "night"
    tv["display"]["motion_error"] = "failed"
    assert at(tv, 15 * HOUR + 60, True) == "day"
    tv["display"]["motion_error"] = None
    assert tv["display"]["motion_sensitivity"] == 1 and saved(tv)["motion_sensitivity"] == 2


def test_one_empty_settings_read_keeps_the_owners_level(tv, monkeypatch):
    night_then_failed_restore(tv)
    real = PowerTV.display_settings
    monkeypatch.setattr(PowerTV, "display_settings", lambda self: {**real(self), "motion_sensitivity": None})
    assert at(tv, 15 * HOUR + 6 * 60, True) == "motion"  # a bad read: nothing forgotten
    assert saved(tv)["motion_sensitivity"] == 2 and tv["display"]["motion_sensitivity"] == 1
    monkeypatch.setattr(PowerTV, "display_settings", real)
    assert at(tv, 15 * HOUR + 11 * 60, True) == "motion"
    assert tv["display"]["motion_sensitivity"] == 2 and "motion_sensitivity" not in saved(tv)


def test_a_not_reported_restore_keeps_the_owners_level(tv):
    tv["screen"].controller.tv_factory = lambda cfg: StubbornTV(tv["display"], tv["calls"])
    at(tv, 15 * HOUR - 120, False)
    assert at(tv, 15 * HOUR, False) == "night"
    tv["display"]["motion_error"] = "not-reported"  # the change's own settings read was a bad one
    assert at(tv, 15 * HOUR + 60, True) == "day"
    assert saved(tv)["motion_sensitivity"] == 2
    tv["display"]["motion_error"] = None
    assert at(tv, 15 * HOUR + 6 * 60, True) == "motion"
    assert tv["display"]["motion_sensitivity"] == 2 and "motion_sensitivity" not in saved(tv)


def test_a_level_the_owner_set_meanwhile_is_left_alone(tv):
    night_then_failed_restore(tv)
    tv["display"]["motion_sensitivity"] = 3  # the owner, on the Picture page
    del tv["calls"][:]
    assert at(tv, 15 * HOUR + 6 * 60, True) == "motion"
    assert tv["display"]["motion_sensitivity"] == 3 and levels(tv) == []
    assert "motion_sensitivity" not in saved(tv)


def test_control_off_restores_the_owners_motion_sensitivity(room):
    room["display"]["motion_sensitivity"] = 3
    sleep_set(room)

    def off(raw):
        raw["sensor"]["enabled"] = False
    room["screen"].configs.mutate(off)
    room["clock"].now += 5
    room["status"]()
    assert room["run"]() == "off"
    room["clock"].now += HOUR
    room["status"]()
    assert samsung(room) == "done"
    assert room["display"]["motion_sensitivity"] == 3 and room["display"]["motion_timer"] == "15"
    assert room["screen"].library.state(sensor_control.SAMSUNG)["saved"] is None


def control_off_with_a_restore_waiting(room, error):
    room["screen"].controller.tv_factory = lambda cfg: StubbornTV(room["display"], room["calls"])
    sleep_set(room)
    room["display"]["motion_error"] = error

    def off(raw):
        raw["sensor"]["enabled"] = False
    room["screen"].configs.mutate(off)
    room["clock"].now += 5
    room["status"]()
    room["run"]()


def restore_later(room):
    room["clock"].now += HOUR
    room["status"]()
    return samsung(room)


def test_a_restore_goes_on_when_the_tv_refuses_the_level(room):
    control_off_with_a_restore_waiting(room, "rejected")
    assert restore_later(room) == "done" and room["display"]["motion_timer"] == "15"


def test_a_bad_read_in_the_restore_keeps_the_owners_level_and_tries_again(room):
    control_off_with_a_restore_waiting(room, "not-reported")
    assert restore_later(room) == "not-confirmed"
    state = room["screen"].library.state(sensor_control.SAMSUNG)
    assert state["want"] == "restore" and state["saved"]["motion_sensitivity"] == 2
    room["display"]["motion_error"] = None
    assert restore_later(room) == "done"
    assert room["display"]["motion_sensitivity"] == 2 and room["display"]["motion_timer"] == "15"


def test_a_restore_that_never_reads_the_level_ends_after_three_tries(room):
    control_off_with_a_restore_waiting(room, "not-reported")
    assert [restore_later(room) for _ in range(3)] == ["not-confirmed"] * 3
    assert room["screen"].library.state(sensor_control.SAMSUNG)["want"] is None  # no endless tries
    assert room["display"]["motion_timer"] == "15"

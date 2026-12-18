from linktolinux.services.gnome_display import LogicalMonitor, arrange_monitors, snap_scale


def _panel() -> LogicalMonitor:
    return LogicalMonitor(0, 0, 1.25, 0, True, "eDP-1", "1920x1080@60", 1920, 1080)


def test_scale_snaps_to_a_value_the_mode_lists() -> None:
    assert snap_scale(1.5, [1.0, 1.25, 1.333333]) == 1.333333
    assert snap_scale(1.0, [1.0, 1.25]) == 1.0
    assert snap_scale(2.0, []) == 1.0


def test_right_placement_keeps_the_built_in_monitor_put() -> None:
    placed = arrange_monitors(
        [_panel()],
        side="right",
        pixel_width=1280,
        pixel_height=720,
        scale=1.0,
        connector="Meta-0",
        mode="1280x720@60",
    )
    builtin, virtual = placed
    assert builtin.x == 0 and builtin.primary is True
    assert virtual.connector == "Meta-0"
    assert virtual.primary is False
    assert virtual.x == 1536
    assert virtual.y == 0


def test_left_and_top_shift_the_built_in_monitor_instead_of_using_negative_coordinates() -> None:
    left = arrange_monitors(
        [_panel()],
        side="left",
        pixel_width=1280,
        pixel_height=720,
        scale=1.0,
        connector="Meta-0",
        mode="1280x720@60",
    )
    assert left[0].connector == "eDP-1" and left[0].x == 1280
    assert left[1].x == 0 and left[1].y == 0
    assert all(monitor.x >= 0 and monitor.y >= 0 for monitor in left)

    top = arrange_monitors(
        [_panel()],
        side="top",
        pixel_width=1280,
        pixel_height=720,
        scale=1.0,
        connector="Meta-0",
        mode="1280x720@60",
    )
    assert top[0].y == 720
    assert top[1].y == 0


def test_bottom_places_the_virtual_monitor_under_the_built_in_display() -> None:
    placed = arrange_monitors(
        [_panel()],
        side="bottom",
        pixel_width=1280,
        pixel_height=720,
        scale=1.0,
        connector="Meta-0",
        mode="1280x720@60",
    )
    builtin, virtual = placed
    assert builtin.y == 0
    assert virtual.y == 864
    assert virtual.primary is False


def test_virtual_monitor_is_not_primary_even_when_the_caller_asks() -> None:
    placed = arrange_monitors(
        [_panel()],
        side="right",
        pixel_width=1280,
        pixel_height=720,
        scale=1.25,
        connector="Meta-0",
        mode="1280x720@60",
    )
    assert placed[-1].primary is False
    assert placed[-1].scale == 1.25
    assert placed[0].primary is True
